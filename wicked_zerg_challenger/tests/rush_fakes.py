"""A small game state for the tests of the eight-worker rush.

Distances, unit groups and cost accounting are real. An order is only written down;
it becomes the observed order of the unit when the test calls ``settle``.
"""

from collections import Counter
from itertools import count
from types import SimpleNamespace

from sc2.data import Race
from sc2.ids.unit_typeid import UnitTypeId as Unit
from sc2.position import Point2
from sc2.units import Units

HOME = Point2((20, 50))
SPAWN = Point2((180, 50))
NATURAL = Point2((160, 50))
COSTS = {
    Unit.DRONE: (50, 0),
    Unit.ZERGLING: (50, 0),
    Unit.OVERLORD: (100, 0),
    Unit.QUEEN: (150, 0),
    Unit.ROACH: (75, 25),
}
HEALTH = {
    Unit.ZERGLING: (35, 0),
    Unit.PROBE: (20, 20),
    Unit.SCV: (45, 0),
    Unit.ZEALOT: (100, 50),
    Unit.MARINE: (45, 0),
    Unit.ROACH: (145, 0),
    Unit.NEXUS: (1000, 1000),
}
HALLS = {Unit.HATCHERY, Unit.NEXUS, Unit.COMMANDCENTER}
STRUCTURES = HALLS | {
    Unit.SPAWNINGPOOL,
    Unit.ROACHWARREN,
    Unit.EXTRACTOR,
    Unit.PYLON,
    Unit.PHOTONCANNON,
    Unit.BARRACKSFLYING,
}
TAGS = count(1)


class Piece:
    """One unit: what the game shows about it and the orders it was given."""

    def __init__(self, game, kind, x, y=50.0, **state):
        self.game = game
        self.tag = next(TAGS)
        self.type_id = kind
        self.place(x, y)
        self.health, self.shield = HEALTH.get(kind, (40, 0))
        self.health_max, self.shield_max = self.health, self.shield
        self.radius = 2.75 if kind in HALLS else 0.375
        self.ground_range = 0.1
        self.weapon_cooldown = 0
        self.energy = 0
        self.is_ready = True
        self.is_flying = False
        self.is_carrying_resource = False
        self.is_structure = kind in STRUCTURES
        self.has_vespene = True
        self.assigned_harvesters = self.ideal_harvesters = 0
        self.order = None
        self.given = []
        vars(self).update(state)

    def place(self, x, y=50.0):
        self.position = self.position_tuple = Point2((x, y))

    def distance_to(self, other):
        return self.position.distance_to(other.position)

    @property
    def order_target(self):
        target = self.order[1] if self.order else None
        return target.tag if isinstance(target, Piece) else target

    @property
    def is_idle(self):
        return self.order is None

    @property
    def is_moving(self):
        return bool(self.order) and self.order[0] == "move"

    @property
    def is_attacking(self):
        return bool(self.order) and self.order[0] == "attack"

    @property
    def is_gathering(self):
        return bool(self.order) and self.order[0] == "gather"

    def _obey(self, name, target=None):
        self.given.append((name, target))
        self.game.orders.append((self, name, target))
        self.game.unit_tags_received_action.add(self.tag)
        return True

    def attack(self, target):
        return self._obey("attack", target)

    def move(self, target):
        return self._obey("move", target)

    def gather(self, target):
        return self._obey("gather", target)

    def build_gas(self, target):
        return self._obey("build_gas", target)

    def hold_position(self):
        return self._obey("hold")

    def train(self, kind):
        minerals, gas = COSTS[kind]
        self.game.minerals -= minerals
        self.game.vespene -= gas
        return self._obey("train", kind)

    def __call__(self, ability, target=None):
        return self._obey(ability, target)


class Game:
    """The part of the bot that the rush reads."""

    def __init__(self, race=Race.Protoss):
        self.enemy_race = race
        self.time = 0.0
        self.minerals, self.vespene = 50, 0
        self.supply_cap, self.supply_used = 12, 8
        self.start_location = HOME
        self.enemy_start_locations = [SPAWN]
        self.expansion_locations_list = [HOME, Point2((40, 50)), NATURAL, SPAWN]
        self.game_info = SimpleNamespace(
            map_center=Point2((100, 50)),
            playable_area=SimpleNamespace(x=0, y=0, right=200, top=100),
        )
        self.state = SimpleNamespace(dead_units=set())
        self.client = SimpleNamespace(
            game_step=8,
            query_pathing=self._path,
            query_pathings=self._paths,
        )
        self.unit_tags_received_action = set()
        self.pending = Counter()
        self.seen = set()
        self.own, self.foes = [], []
        self.patches, self.geysers = [], []
        self.orders, self.built = [], []

    async def _path(self, start, end):
        return start.distance_to(end)

    async def _paths(self, pairs):
        return [start.distance_to(end) for start, end in pairs]

    def add(self, kind, x, y=50.0, amount=1, **state):
        pieces = [Piece(self, kind, x, y, **state) for _ in range(amount)]
        self.own.extend(pieces)
        return pieces[0] if amount == 1 else pieces

    def add_foe(self, kind, x, y=50.0, amount=1, **state):
        pieces = [Piece(self, kind, x, y, **state) for _ in range(amount)]
        self.foes.extend(pieces)
        return pieces[0] if amount == 1 else pieces

    def settle(self):
        """Start the next step: given orders are now visible on the units."""
        for piece in self.own:
            if piece.given:
                piece.order = piece.given[-1]
                piece.given = []
        self.orders.clear()
        self.unit_tags_received_action.clear()

    def _group(self, pieces, wanted):
        return Units((p for p in pieces if wanted(p.type_id)), self)

    units = property(lambda s: s._group(s.own, lambda kind: kind not in STRUCTURES))
    workers = property(lambda s: s._group(s.own, lambda kind: kind == Unit.DRONE))
    larva = property(lambda s: s._group(s.own, lambda kind: kind == Unit.LARVA))
    townhalls = property(lambda s: s._group(s.own, lambda kind: kind in HALLS))
    structures = property(lambda s: s._group(s.own, lambda kind: kind in STRUCTURES))
    gas_buildings = property(
        lambda s: s._group(s.own, lambda kind: kind == Unit.EXTRACTOR)
    )
    enemy_units = property(
        lambda s: s._group(s.foes, lambda kind: kind not in STRUCTURES)
    )
    enemy_structures = property(
        lambda s: s._group(s.foes, lambda kind: kind in STRUCTURES)
    )
    mineral_field = property(lambda s: Units(s.patches, s))
    vespene_geyser = property(lambda s: Units(s.geysers, s))
    supply_left = property(lambda s: s.supply_cap - s.supply_used)

    @staticmethod
    def _distance_units_to_pos(units, position):
        return (unit.distance_to(position) for unit in units)

    def already_pending(self, kind):
        return self.pending[kind]

    def in_pathing_grid(self, position):
        return True

    def is_visible(self, position):
        return position in self.seen

    async def build(self, kind, near, **options):
        self.built.append((kind, near))
        return True

    async def get_next_expansion(self):
        return Point2((40, 50))


def last_orders(pieces):
    """The last order of each unit in this step, or None."""
    return [p.given[-1] if p.given else None for p in pieces]
