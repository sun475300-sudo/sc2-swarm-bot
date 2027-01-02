import logging

logger = logging.getLogger("WickedZergBotProImpl")


# -*- coding: utf-8 -*-
"""
WickedZergBotPro Implementation - on_step implementation

This file implements the on_step method for WickedZergBotPro.
It can be integrated into the existing wicked_zerg_bot_pro.py file,
or imported and used separately.
"""

try:
    from sc2.bot_ai import BotAI
except ImportError:

    class BotAI:
        pass


import json
import shutil
import time
import traceback
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from blackboard import Blackboard
from bot_step_integration import BotStepIntegrator
from difficulty_progression import DifficultyProgression
from game_config import GameConfig
from personality_module import PersonalityMode, PersonalityModule

from utils.game_result import normalize_result, outcome_label
from utils.logger import setup_logger
from worker_rush_defense import WorkerRushDefense


class WickedZergBotProImpl(BotAI):
    """
    WickedZergBotPro on_step implementation.

    This class extends the existing WickedZergBotPro or
    can be integrated into the existing class.
    """

    def __init__(
        self,
        train_mode: bool = False,
        instance_id: int = 0,
        personality: str = "serral",
        opponent_race=None,
        game_count: int = 0,
        learning_rate: Optional[float] = None,
        show_debug_overlay: bool = True,
        opening: str = "standard",
    ):
        """Initialize WickedZergBotPro."""
        super().__init__()
        self.train_mode = train_mode
        self.show_debug_overlay = show_debug_overlay
        if opening not in {"standard", "pool-pressure"}:
            raise ValueError(f"Unknown opening: {opening}")
        self.opening = opening
        # 결과 기록에 남길, 실제로 진행한 오프닝
        self.played_opening = opening
        self.pool_pressure = None
        self.atlas_opening = None
        self.worker_rush = WorkerRushDefense(self)
        self.eight_worker_rush = None
        self.instance_id = instance_id
        self.personality_type = (
            personality  # Store the requested personality type (string)
        )
        self.personality = None  # Will be the actual module instance
        self.opponent_race = opponent_race
        self.game_count = game_count
        self.learning_rate = learning_rate

        # Initialize managers (lazy loading)
        self.blackboard = Blackboard()  # * Blackboard (Single Source of Truth) *
        self.defense_coordinator = None  # * DefenseCoordinator (Unified Defense) *
        self.early_defense = None  # * EarlyDefenseSystem (0-3 min rush defense) *
        self.production_controller = (
            None  # * ProductionController (Dynamic Authority) *
        )
        self.intel = None
        self.economy = None
        self.production = None
        self.combat = None
        self.scout = None
        self.micro = None
        self.idle_units = None  # * IdleUnitManager (Idle unit harassment) *

        # Difficulty Progression System
        self.difficulty_progression = DifficultyProgression()
        self.current_difficulty = None  # Will be set in on_start()
        self.queen_manager = None

        # Advanced managers (initialized in on_start)
        self.strategy_manager = None  # Race-specific strategies + Emergency Mode
        self.performance_optimizer = None  # Distance caching + spatial indexing
        self.formation_controller = None  # PID-based smooth movement
        self.rogue_tactics = None  # Baneling drop + larva saving
        self.transformer_model = None  # Transformer decision model
        self.hierarchical_rl = None  # Hierarchical RL agent
        self.aggressive_strategies = None  # Early game aggressive strategies

        # Step integrator initialization
        self._step_integrator = None

        # * Scoring System + Real-time Awareness Engine *
        self.scoring_system = None
        self.awareness_engine = None

        # * Feature 85: Build Order Timing Log *
        self._build_order_log: List[Dict[str, Any]] = []
        self._tracked_structure_tags: set = set()

        # * Feature 86: Unit Lost Tracking *
        self._units_lost: List[Dict[str, Any]] = []
        self._workers_created: int = 0
        self._expansions_built: int = 0

    def do(self, action, *args, **kwargs):
        """모든 유닛 명령이 지나가는 곳. 일꾼 러시 동안 엇갈리는 일벌레 명령을 막는다."""
        if not isinstance(action, bool) and not self.worker_rush.allows(action):
            return False
        return super().do(action, *args, **kwargs)

    async def on_start(self):
        """
        Called when the bot starts.

        Initializes all managers:
        - Strategy Manager: Race-specific strategies, Emergency Mode
        - Performance Optimizer: Distance caching, spatial indexing
        - PID Controller: Smooth unit movement
        - Rogue Tactics: Baneling drop, larva saving
        - Transformer Model: Decision making (training mode)
        - ProductionResilience: Safe unit production with retry logic
        """
        await super().on_start()

        self.logger = setup_logger("WickedZergBot")
        self.logger.info("on_start: Initializing all managers...")
        self._starting_base_tags = {base.tag for base in self.townhalls.ready}

        # === 0. Blackboard (Central State) ===
        # Already initialized in __init__, but logging here
        if self.blackboard:
            self.logger.info("[*] Blackboard active")

        # === 0.1 Resource Manager (Thread-safe resource reservation) ===
        try:
            from core.resource_manager import ResourceManager

            self.resource_manager = ResourceManager(self)
            self.logger.info(
                "[*] ResourceManager initialized (thread-safe reservation system)"
            )
        except ImportError as e:
            self.logger.warning(f"ResourceManager not available: {e}")
            self.resource_manager = None

        # === 0.05 Difficulty Progression ===
        try:
            map_name = (
                self.game_info.map_name if hasattr(self, "game_info") else "Unknown"
            )
            opponent_race = self.enemy_race if hasattr(self, "enemy_race") else None

            if opponent_race and self.difficulty_progression:
                self.current_difficulty = (
                    self.difficulty_progression.get_recommended_difficulty(
                        map_name, opponent_race
                    )
                )
                self.logger.info(
                    f"[DIFFICULTY] Map: {map_name}, Opponent: {opponent_race.name}"
                )
                self.logger.info(
                    f"[DIFFICULTY] Recommended Difficulty: {self.current_difficulty.name}"
                )

                # Print stats summary if available
                stats_summary = self.difficulty_progression.get_stats_summary(
                    map_name, opponent_race
                )
                if "No stats" not in stats_summary:
                    self.logger.info(stats_summary)
            else:
                # Fallback
                try:
                    from sc2.data import Difficulty

                    self.current_difficulty = Difficulty.Medium
                    self.logger.info("[DIFFICULTY] Using fallback difficulty: Easy")
                except ImportError:
                    self.current_difficulty = None
        except Exception as e:
            self.logger.info(f"[DIFFICULTY] Error getting recommended difficulty: {e}")
            try:
                from sc2.data import Difficulty

                self.current_difficulty = Difficulty.Medium
            except ImportError:
                self.current_difficulty = None

        # ========== MANAGER INITIALIZATION (Factory Pattern) ==========
        # 기존 650줄의 중복 코드를 간결한 factory pattern으로 대체
        try:
            from core.manager_factory import ManagerFactory
            from core.manager_registry import get_all_manager_configs

            # Factory 생성 및 매니저 등록
            factory = ManagerFactory(self)
            factory.register_managers(get_all_manager_configs())

            # 모든 매니저 초기화 (의존성 순서 자동 관리)
            stats = factory.initialize_all(verbose=True)

            # Factory를 bot에 저장 (나중에 매니저 조회용)
            self.manager_factory = factory

            logger.info(
                f"\n[BOT] [*] Manager initialization complete: {stats['succeeded']}/{stats['total']} succeeded [*]\n"
            )

        except ImportError as e:
            self.logger.error(f"ManagerFactory not available: {e}")
            self.logger.error("ManagerFactory is required! Cannot continue without it.")
            raise ImportError(
                "ManagerFactory is required for bot initialization"
            ) from e

        # === Map Memory System 시작 ===
        if hasattr(self, "map_memory") and self.map_memory:
            try:
                await self.map_memory.on_start()
                self.logger.info("MapMemorySystem started - Enemy tracking active")
            except Exception as e:
                self.logger.warning(f"MapMemorySystem on_start failed: {e}")
                traceback.print_exc()

        # === Personality Module (Jarvis) ===
        try:
            mode = PersonalityMode.NEUTRAL
            if self.personality_type:
                p_type = self.personality_type.lower()
                if "serral" in p_type or "cocky" in p_type:
                    mode = PersonalityMode.COCKY
                elif "maru" in p_type or "polite" in p_type:
                    mode = PersonalityMode.POLITE
                elif "dark" in p_type:
                    mode = PersonalityMode.COCKY
                elif "silent" in p_type:
                    mode = PersonalityMode.SILENT

            self.personality = PersonalityModule(
                self,
                mode=mode,
                knowledge_manager=getattr(self, "knowledge_manager", None),
                opponent_modeling=getattr(self, "opponent_modeling", None),
            )
            self.logger.info(
                f"[*] PersonalityModule initialized (Jarvis active, Mode: {mode.value})"
            )
        except Exception as e:
            self.logger.warning(f"Failed to initialize PersonalityModule: {e}")
            traceback.print_exc()

        # === RL Agent initialization (train_mode only) ===
        self.rl_agent = None
        if self.train_mode:
            try:
                import os as _os

                from local_training.rl_agent import RLAgent

                initial_lr = self.learning_rate if self.learning_rate else 0.001
                model_path = str(
                    Path(__file__).parent
                    / "local_training"
                    / "models"
                    / "rl_agent_model.npz"
                )
                self.rl_agent = RLAgent(learning_rate=initial_lr, model_path=model_path)
                if _os.path.exists(model_path):
                    self.logger.info(
                        f"[RL_AGENT] Loaded existing model from {model_path}"
                    )
                self.logger.info(
                    f"[RL_AGENT] Initialized (lr={initial_lr}, train_mode=True)"
                )
            except ImportError as e:
                self.logger.info(f"[RL_AGENT] Not available: {e}")
            except Exception as e:
                self.logger.info(f"[RL_AGENT] Initialization failed: {e}")
                traceback.print_exc()

        # === Model Hot Reloader (게임 중 모델 자동 갱신) ===
        self.hot_reloader = None
        if self.rl_agent is not None:
            try:
                from local_training.hot_reload import ModelHotReloader

                self.hot_reloader = ModelHotReloader(self.rl_agent)
                self.logger.info(
                    "[HOT_RELOAD] [*] ModelHotReloader initialized (30s interval)"
                )
            except ImportError:
                pass
            except Exception as e:
                self.logger.info(f"[HOT_RELOAD] Initialization failed: {e}")

        # === Hierarchical RL System initialization ===
        self.hierarchical_rl = None
        try:
            from local_training.hierarchical_rl.improved_hierarchical_rl import (
                HierarchicalRLSystem,
            )

            self.hierarchical_rl = HierarchicalRLSystem()
            self.logger.info(f"[HIERARCHICAL_RL] Initialized (Shadow Mode Active)")
        except ImportError as e:
            self.logger.info(f"[HIERARCHICAL_RL] Not available: {e}")
        except Exception as e:
            self.logger.info(f"[HIERARCHICAL_RL] Initialization failed: {e}")
            traceback.print_exc()

        # === Situational Awareness Module Integration (Stage 5) ===
        self.situational_awareness = None
        try:
            from core.situational_awareness import SituationalAwareness

            self.situational_awareness = SituationalAwareness(self)
            self.logger.info(
                f"[SITUATIONAL_AWARENESS] Initialized (SITREP Generation Active)"
            )
        except ImportError as e:
            self.logger.info(f"[SITUATIONAL_AWARENESS] Not available: {e}")
        except Exception as e:
            self.logger.info(f"[SITUATIONAL_AWARENESS] Initialization failed: {e}")
            traceback.print_exc()

        if self.opening == "pool-pressure" and self.enemy_start_locations:
            from strategy.pool_pressure import PoolPressure

            self.pool_pressure = PoolPressure(self)
            self.client.game_step = self.pool_pressure.STEP
        elif (
            GameConfig.USE_ATLAS_OPENING
            and not self.train_mode
            and self.production_controller
        ):
            from strategy.atlas_opening import AtlasOpening

            self.atlas_opening = AtlasOpening(self)

        # 따로 요청한 오프닝은 그대로 두고 기본 오프닝만 대신한다.
        if (
            GameConfig.USE_EIGHT_WORKER_RUSH
            and self.opening == "standard"
            and not self.train_mode
        ):
            self.eight_worker_rush = self._prepare_eight_worker_rush()

        # === Step integrator initialization ===
        self._step_integrator = BotStepIntegrator(self)

        # *** 학습된 데이터 적용 (모든 매니저 초기화 완료 후) ***
        try:
            if hasattr(self, "economy") and hasattr(self.economy, "balancer"):
                self.economy.balancer.apply_learned_economy_weights()
                self.logger.info(
                    "[OK] Applied learned economy fundamentals to EconomyCombatBalancer"
                )
        except Exception as e:
            self.logger.info(f"[WARNING] Failed to apply learned economy weights: {e}")
            traceback.print_exc()

        # *** Opponent Modeling - Load previous data and start tracking ***
        if hasattr(self, "opponent_modeling") and self.opponent_modeling:
            try:
                # Detect opponent ID (player name or ID)
                opponent_id = None
                if hasattr(self, "opponent_id"):
                    opponent_id = self.opponent_id
                elif hasattr(self, "enemy_name"):
                    opponent_id = self.enemy_name
                else:
                    # Fallback: use enemy race as identifier
                    opponent_id = f"AI_{self.enemy_race.name if hasattr(self, 'enemy_race') else 'Unknown'}"

                # Start tracking
                self.opponent_modeling.on_game_start(
                    opponent_id,
                    self.enemy_race if hasattr(self, "enemy_race") else None,
                )
                self.logger.info(
                    f"[OPPONENT_MODELING] Started tracking opponent: {opponent_id}"
                )

                # Get strategy prediction
                predicted_strategy, confidence = (
                    self.opponent_modeling.get_predicted_strategy()
                )
                if predicted_strategy:
                    self.logger.info(
                        f"[OPPONENT_MODELING] Predicted strategy: {predicted_strategy} (confidence: {confidence:.2%})"
                    )
                    counter_units = self.opponent_modeling.get_counter_recommendations()
                    self.logger.info(
                        f"[OPPONENT_MODELING] Recommended counters: {counter_units}"
                    )
            except Exception as e:
                self.logger.warning(f"OpponentModeling on_start error: {e}")
                traceback.print_exc()

        # === Scoring System + Real-time Awareness Engine ===
        try:
            from scoring_system import ScoringSystem

            self.scoring_system = ScoringSystem(self)
            self.logger.info("[*] ScoringSystem initialized (10-domain scoring)")
        except Exception as e:
            self.logger.warning(f"ScoringSystem not available: {e}")

        try:
            from realtime_awareness_engine import RealtimeAwarenessEngine

            self.awareness_engine = RealtimeAwarenessEngine(self)
            self.logger.info(
                "[*] RealtimeAwarenessEngine initialized (14-pattern detection)"
            )
        except Exception as e:
            self.logger.warning(f"RealtimeAwarenessEngine not available: {e}")

        self.logger.info(f"on_start complete. Enemy race: {self.opponent_race}")

    async def on_step(self, iteration: int):
        """
        Called every game step.

        This method executes actual game logic and training logic.

        NOTE: 모든 매니저 호출은 BotStepIntegrator에서 처리됨
        - StrategyManager: 종족별 전략 + Emergency Mode
        - RogueTacticsManager: 맹독충 드랍 + 라바 세이빙
        - AggressiveStrategies: 초반 공격 전략 (12풀, 맹독충 올인 등)
        중복 호출 방지를 위해 여기서는 호출하지 않음
        """
        # *** 시간 제한: 30분(1800초) 강제 종료 (충분한 학습 시간 확보) - train_mode일 때만 ***
        if self.train_mode and self.time > 1800:
            if not hasattr(self, "_game_ended"):
                self._game_ended = True
                self.logger.info(
                    f"[GAME] Time limit reached ({int(self.time)}s). Surrendering for fast training."
                )
                await self.client.leave()
            return

        # Store iteration as attribute for other modules to access
        self.iteration = iteration
        # 초반 공격이 경기를 맡아도 결과 기록에 쓸 수는 계속 센다.
        if iteration % 22 == 0:
            self._track_units()
            self._track_build_order()
        if self.eight_worker_rush is not None:
            if await self._step_eight_worker_rush():
                return
        self.worker_rush.on_step()
        if self.pool_pressure is not None:
            if await self.pool_pressure.on_step():
                return
            self.pool_pressure = None

        # 전략 선택 (한 번만 실행)
        if (
            not self.atlas_opening
            and self.aggressive_strategies
            and not self.aggressive_strategies._strategy_decided
        ):
            enemy_race = str(getattr(self, "enemy_race", "Unknown"))
            self.aggressive_strategies.select_strategy(enemy_race)

        if self._step_integrator is None:
            self._step_integrator = BotStepIntegrator(self)

        # Execute integrated on_step (모든 핵심 매니저 포함)
        await self._step_integrator.on_step(iteration)

        # * Scoring System: 실시간 점수 평가 *
        if self.scoring_system:
            try:
                self.scoring_system.on_step(iteration)
            except Exception:
                pass

        # * Awareness Engine: 실시간 상황 인식 + 자동 대응 *
        if self.awareness_engine:
            try:
                self.awareness_engine.on_step(iteration)
            except Exception:
                pass

        # Personality module is called in bot_step_integration.py; do not call here.

    def _prepare_eight_worker_rush(self):
        """일벌레 8기로 시작한 경기면 공격을 준비하고 아니면 None을 돌려준다."""
        try:
            from strategy.eight_worker_rush import EightWorkerRush

            if not EightWorkerRush.fits(self):
                return None
            rush = EightWorkerRush(self)
            self.logger.info(
                f"[RUSH] Chosen against {self.enemy_race}: {rush.settings}"
            )
            return rush
        except Exception:
            self.logger.exception("[RUSH] Not available, the normal bot plays")
            return None

    async def _step_eight_worker_rush(self) -> bool:
        """공격이 스스로 끝나거나 오류가 나면 일반 운영으로 넘긴다."""
        rush = self.eight_worker_rush
        try:
            in_control = await rush.on_step()
            self.played_opening = "eight-worker-rush"
        except Exception:
            self.logger.exception("[RUSH] Error, the normal bot takes over")
            in_control = False
        if not in_control:
            rush.restore_game_step()
            self.eight_worker_rush = None
        return in_control

    async def on_end(self, game_result):
        try:
            await self._finish_game(normalize_result(game_result))
            await super().on_end(game_result)
        finally:
            self._reset_all_managers()

    async def _finish_game(self, game_result):
        self.logger.info(f"Game ended with result: {game_result}")

        self._finalize_scores(game_result)
        await self._finish_personality_and_intel(game_result)
        self._record_opponent_result(game_result)
        if self.train_mode:
            self._finish_training(game_result)
            if game_result in ("Victory", "Defeat"):
                self._record_curriculum_result(game_result)
            if getattr(self, "game_analytics", None):
                self._record_analytics(game_result)
        self._save_game_logs(game_result)

    def _finalize_scores(self, game_result):
        # * Scoring System: 게임 종료 점수 계산 *
        if self.scoring_system:
            try:
                result_key = outcome_label(game_result)
                score_report = self.scoring_system.on_game_end(result_key)
                logger.info(f"\n{self.scoring_system.get_summary()}")
                self.logger.info(
                    f"[SCORING] Total: {score_report.get('total_score', 0):.0f} | "
                    f"Peak Supply: {score_report.get('peak_supply', 0)} | "
                    f"Engagements: {score_report.get('engagements_won', 0)}W/"
                    f"{score_report.get('engagements_lost', 0)}L"
                )
            except Exception as e:
                self.logger.warning(f"ScoringSystem on_end error: {e}")

        # * Awareness Engine: 최종 상황 요약 *
        if self.awareness_engine:
            try:
                self.logger.info(
                    f"[AWARENESS] Final: {self.awareness_engine.get_situation_summary()}"
                )
            except Exception:
                pass

    async def _finish_personality_and_intel(self, game_result):
        try:
            if self.personality and game_result == "Victory":
                await self.personality.on_victory()
            elif self.personality and game_result == "Defeat":
                await self.personality.on_defeat()
        except Exception as exc:
            self.logger.warning(f"Personality on_end error: {exc}")

        if self.intel:
            try:
                self.intel.save_data()
            except Exception as exc:
                self.logger.warning(f"Intel save error: {exc}")

    def _record_opponent_result(self, game_result):
        # *** Opponent Modeling - Save game data for learning ***
        if hasattr(self, "opponent_modeling") and self.opponent_modeling:
            try:
                won = game_result == "Victory"
                lost = game_result == "Defeat"

                # Record game outcome
                self.opponent_modeling.on_game_end(won, lost)
                self.logger.info(
                    f"[OPPONENT_MODELING] Game data saved. Opponent model updated."
                )

                # Print learning summary every 5 games
                if self.opponent_modeling.current_opponent:
                    model = self.opponent_modeling.opponent_models.get(
                        self.opponent_modeling.current_opponent
                    )
                    if model and model.games_played > 0 and model.games_played % 5 == 0:
                        self.logger.info(
                            f"[OPPONENT_MODELING] Opponent: {self.opponent_modeling.current_opponent}"
                        )
                        self.logger.info(
                            f"Games: {model.games_played}, Wins: {model.games_won}, Losses: {model.games_lost}"
                        )
                        self.logger.info(
                            f"Win rate: {model.games_won / model.games_played * 100:.1f}%"
                        )
            except Exception as e:
                self.logger.warning(f"OpponentModeling on_end error: {e}")
                traceback.print_exc()

    def _finish_training(self, game_result):
        try:
            # *** NEW: Analyze victory/defeat conditions for detailed reward ***
            game_won = game_result == "Victory"
            game_lost = game_result == "Defeat"

            # Default rewards
            game_outcome_reward = 0.0

            # Use VictoryConditionsLearner for detailed analysis
            if hasattr(self, "_victory_learner") and self._victory_learner:
                if game_won:
                    conditions, reward = self._victory_learner.analyze_game_result(
                        self, "Victory"
                    )
                    game_outcome_reward = reward
                    logger.info(f"\n[VICTORY] Conditions met: {', '.join(conditions)}")
                    self.logger.info(f"[VICTORY] Total reward: {reward:.1f}")
                elif game_lost:
                    conditions, penalty = self._victory_learner.analyze_game_result(
                        self, "Defeat"
                    )
                    game_outcome_reward = penalty
                    logger.info(f"\n[DEFEAT] Conditions: {', '.join(conditions)}")
                    self.logger.info(f"[DEFEAT] Total penalty: {penalty:.1f}")

                # 통계 출력 (10게임마다)
                total_games = len(self._victory_learner.victory_patterns) + len(
                    self._victory_learner.defeat_patterns
                )
                if total_games % 10 == 0 and total_games > 0:
                    self._victory_learner.print_analysis()
            else:
                # Fallback: Simple reward
                if game_won:
                    game_outcome_reward = 10.0
                elif game_lost:
                    game_outcome_reward = -5.0

            # CRITICAL FIX: Initialize parameters_updated counter
            self.parameters_updated = 0

            # *** Adaptive Learning Rate Update (최우선) ***
            if (game_won or game_lost) and getattr(self, "adaptive_lr", None):
                new_lr = self.adaptive_lr.update(game_won)

                # 학습률이 조정되었으면 RL Agent에 적용
                if new_lr and hasattr(self, "rl_agent") and self.rl_agent:
                    self.rl_agent.learning_rate = new_lr
                    self.logger.info(
                        f"[ADAPTIVE_LR] [OK] RL Agent 학습률 업데이트: {new_lr:.6f}"
                    )

                # 10게임마다 통계 출력
                if self.adaptive_lr.total_games % 10 == 0:
                    self.logger.info(self.adaptive_lr.get_summary())

            # RL agent: end episode and perform learning (CRITICAL!)
            if hasattr(self, "rl_agent") and self.rl_agent:
                # End episode triggers backpropagation and weight update
                # (경험 데이터는 end_episode 내부에서 자동 저장)
                training_stats = self.rl_agent.end_episode(
                    final_reward=game_outcome_reward, save_experience=True
                )

                # Check if learning occurred (steps > 0 means rewards were collected)
                if training_stats.get("steps", 0) > 0:
                    self.parameters_updated = 1  # Mark that learning occurred
                    self.logger.info(f"[TRAINING] [OK] Neural network updated!")
                    self.logger.info(
                        f"Loss: {training_stats.get('loss', 0):.4f}, Avg Reward: {training_stats.get('avg_reward', 0):.3f}"
                    )
                    self.logger.info(
                        f"Steps: {training_stats.get('steps', 0)}, ε={training_stats.get('epsilon', 0):.3f}, LR={training_stats.get('learning_rate', 0):.6f}"
                    )
                else:
                    self.logger.info(
                        f"[TRAINING] No learning this episode (no rewards collected)"
                    )

                # 모델 검증 (게임 결과 기록)
                game_time = getattr(self, "time", 0)
                self.rl_agent.validate(game_won, game_time)

                # 배포 가능 여부 확인 (10 게임마다)
                if self.rl_agent.episode_count % 10 == 0:
                    ready, reason = self.rl_agent.is_ready_for_deployment()
                    if ready:
                        self.logger.info(
                            f"[RL_AGENT] [*] MODEL READY FOR DEPLOYMENT [*]"
                        )
                    else:
                        self.logger.info(f"[RL_AGENT] Training progress: {reason}")

                # Save model
                if hasattr(self.rl_agent, "save_model"):
                    # 시작할 때 읽은 파일에 저장한다(실행 위치와 무관).
                    self.rl_agent.save_model()

            # Reset reward system
            if hasattr(self, "_reward_system"):
                self._reward_system.reset()

        except Exception as e:
            self.logger.info(f"[WARNING] Training end logic error: {e}")
            traceback.print_exc()

    def _record_curriculum_result(self, game_result):
        try:
            curriculum = getattr(self, "curriculum", None)
            if curriculum is None:
                from local_training.curriculum_manager import CurriculumManager

                curriculum = CurriculumManager()
                self.curriculum = curriculum

            # * 상대 종족 감지 *
            opponent_race = None
            try:
                if hasattr(self, "enemy_race") and self.enemy_race:
                    opponent_race = str(self.enemy_race).replace("Race.", "")
                elif hasattr(self, "_enemy_race"):
                    opponent_race = str(self._enemy_race).replace("Race.", "")
                # 적 유닛/건물에서 종족 추론
                elif hasattr(self, "enemy_units") and self.enemy_units:
                    enemy_unit = self.enemy_units.first
                    if hasattr(enemy_unit, "race"):
                        opponent_race = str(enemy_unit.race).replace("Race.", "")
                elif hasattr(self, "enemy_structures") and self.enemy_structures:
                    enemy_struct = self.enemy_structures.first
                    if hasattr(enemy_struct, "race"):
                        opponent_race = str(enemy_struct.race).replace("Race.", "")
            except Exception as e:
                self.logger.warning(
                    f"[WickedZergBot] Opponent race detection suppressed: {e}"
                )

            if opponent_race:
                self.logger.info(f"[RACE] 상대 종족: {opponent_race}")

            if game_result == "Victory":
                promoted = curriculum.record_win(opponent_race)
                if promoted:
                    self.logger.info(
                        "[CURRICULUM] [*][*][*] 다음 단계로 승격! [*][*][*]"
                    )
            elif game_result == "Defeat":
                demoted = curriculum.record_loss(opponent_race)
                if demoted:
                    self.logger.info("[CURRICULUM] 난이도 하향 - 연습 더 필요")

            # 현재 진행 상황 출력
            progress = curriculum.get_progress_info()
            self.logger.info(
                f"[CURRICULUM] 현재 단계: {progress['level_name']} "
                f"({progress['wins_at_current_level']}/{progress['wins_required']}승)"
            )
            self.logger.info(f"[CURRICULUM] 최종 목표: CheatInsane AI 격파!")

            # * 종족별 승률 출력 *
            curriculum.print_race_stats()

        except Exception as e:
            self.logger.info(f"[WARNING] Curriculum manager error: {e}")

    def _record_analytics(self, game_result):
        map_name = getattr(getattr(self, "game_info", None), "map_name", "Unknown")
        try:
            # 추가 통계 수집
            additional_stats = {
                "worker_count": (
                    self.workers.amount if hasattr(self, "workers") else 0
                ),
                "army_count": self.units.amount if hasattr(self, "units") else 0,
                "base_count": (
                    self.townhalls.amount if hasattr(self, "townhalls") else 0
                ),
                "pool_timing": getattr(self, "pool_timing", 0),
                "first_expand_timing": getattr(self, "first_expand_timing", 0),
                "minerals": self.minerals if hasattr(self, "minerals") else 0,
                "vespene": self.vespene if hasattr(self, "vespene") else 0,
            }

            # 실제 난이도 가져오기
            difficulty_str = "Easy"  # 기본값
            if hasattr(self, "current_difficulty") and self.current_difficulty:
                difficulty_str = self.current_difficulty.name

            # 게임 분석 기록
            self.game_analytics.record_game(
                game_id=getattr(self, "game_count", 0),
                map_name=map_name,
                opponent_race=str(getattr(self, "enemy_race", "Unknown")).replace(
                    "Race.", ""
                ),
                difficulty=difficulty_str,
                result=str(game_result),
                game_time=(
                    getattr(self, "time", 0.0) if hasattr(self, "time") else 0.0
                ),
                additional_stats=additional_stats,
            )

            # 난이도 진행도 시스템에도 기록
            if hasattr(self, "difficulty_progression") and self.difficulty_progression:
                try:
                    opponent_race = getattr(self, "enemy_race", None)
                    won = game_result == "Victory"

                    if (
                        game_result in ("Victory", "Defeat")
                        and opponent_race
                        and hasattr(self, "current_difficulty")
                        and self.current_difficulty
                    ):
                        self.difficulty_progression.record_game(
                            map_name=map_name,
                            opponent_race=opponent_race,
                            difficulty=self.current_difficulty,
                            won=won,
                        )
                        self.logger.info(
                            f"[DIFFICULTY] Recorded: {map_name} vs {opponent_race.name} ({self.current_difficulty.name}): {'WIN' if won else 'LOSS'}"
                        )
                except Exception as e:
                    self.logger.info(
                        f"[DIFFICULTY] Error recording to progression system: {e}"
                    )

            # 10게임마다 통계 요약 출력
            if self.game_analytics.total_games % 10 == 0:
                self.logger.info(self.game_analytics.get_summary())

            # 종족별 조언 (20게임마다)
            if self.game_analytics.total_games % 20 == 0:
                opponent_race = str(getattr(self, "enemy_race", "Unknown")).replace(
                    "Race.", ""
                )
                advice = self.game_analytics.get_race_specific_advice(opponent_race)
                if advice:
                    self.logger.info(advice)

        except Exception as e:
            self.logger.info(f"[WARNING] Game analytics error: {e}")

    def _save_game_logs(self, game_result):
        # *** Phase 22: Game Result Reporter - 경기 결과 자동 보고서 ***
        try:
            # GameDataLogger 종료 처리
            if hasattr(self, "game_data_logger") and self.game_data_logger:
                self.game_data_logger.finalize_game(game_result)

                # GameResultReporter로 보고서 생성
                if hasattr(self, "game_result_reporter") and self.game_result_reporter:
                    report_text = self.game_result_reporter.generate_report(
                        self.game_data_logger.game_data
                    )
                    logger.info("\n" + report_text)

                    # Discord용 한줄 요약도 생성
                    quick_summary = self.game_result_reporter.generate_quick_summary(
                        self.game_data_logger.game_data
                    )
                    logger.info(f"\n[QUICK SUMMARY] {quick_summary}")

                    # 봇에 요약 저장 (JARVIS Discord 전송용)
                    self._game_quick_summary = quick_summary
                    self._game_report_text = report_text
        except Exception as e:
            self.logger.info(f"[WARNING] Game result reporter error: {e}")

        # * Feature 81: Structured Game Result Logging *
        try:
            self._save_structured_game_result(game_result)
        except Exception as e:
            self.logger.info(f"[WARNING] Structured game result logging error: {e}")

        # * Feature 84: Replay Auto-Organization *
        try:
            self._organize_replay(game_result)
        except Exception as e:
            self.logger.info(f"[WARNING] Replay organization error: {e}")

        # * Feature 85: Save Build Order Timing Log *
        try:
            self._save_build_order_log()
        except Exception as e:
            self.logger.info(f"[WARNING] Build order log save error: {e}")

        # Store training result for run_with_training.py
        self._training_result = {
            "game_result": str(game_result),
            "game_time": getattr(self, "time", 0.0) if hasattr(self, "time") else 0.0,
            "build_order_score": getattr(self, "build_order_score", None),
            "loss_reason": getattr(self, "loss_reason", None),
            "parameters_updated": getattr(self, "parameters_updated", 0),
        }

    # =========================================================================
    # Feature 81: Structured Game Result Logging
    # =========================================================================
    def _save_structured_game_result(self, game_result) -> None:
        """Save a structured game result dict to logs/game_results.json."""
        result_label = outcome_label(game_result)

        # Gather opponent race
        opp_race = "Unknown"
        try:
            if hasattr(self, "enemy_race") and self.enemy_race:
                opp_race = str(self.enemy_race).replace("Race.", "")
        except Exception as e:
            self.logger.warning(f"[WickedZergBot] Opp race lookup suppressed: {e}")

        # Gather stats
        game_duration = getattr(self, "time", 0.0) if hasattr(self, "time") else 0.0
        final_supply = (
            getattr(self, "supply_used", 0) if hasattr(self, "supply_used") else 0
        )
        final_minerals = (
            getattr(self, "minerals", 0) if hasattr(self, "minerals") else 0
        )
        final_vespene = getattr(self, "vespene", 0) if hasattr(self, "vespene") else 0
        workers_created = getattr(self, "_workers_created", 0)
        expansions_built = getattr(self, "_expansions_built", 0)

        # Units killed / lost counts
        units_killed = 0
        units_lost_count = len(getattr(self, "_units_lost", []))
        try:
            if hasattr(self, "state") and hasattr(self.state, "score"):
                score = self.state.score
                units_killed = getattr(score, "killed_value_units", 0)
        except Exception as e:
            self.logger.warning(f"[WickedZergBot] Units killed stat suppressed: {e}")

        game_result_entry = {
            "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
            "result": result_label,
            "opponent_race": opp_race,
            "opening": self.played_opening,
            "game_duration_seconds": round(game_duration, 1),
            "final_supply": final_supply,
            "final_minerals": final_minerals,
            "final_vespene": final_vespene,
            "units_killed": units_killed,
            "units_lost": units_lost_count,
            "workers_created": workers_created,
            "expansions_built": expansions_built,
            "units_lost_details": getattr(self, "_units_lost", []),
        }

        logs_dir = Path(__file__).parent / "logs"
        logs_dir.mkdir(parents=True, exist_ok=True)
        results_file = logs_dir / "game_results.json"

        # Load existing or create new list (최대 500게임까지만 보관)
        MAX_GAME_RESULTS = 500
        existing = []
        if results_file.exists():
            try:
                with open(results_file, "r", encoding="utf-8") as f:
                    existing = json.load(f)
                if not isinstance(existing, list):
                    existing = []
            except (json.JSONDecodeError, IOError):
                existing = []

        existing.append(game_result_entry)

        # 오래된 기록 로테이션
        if len(existing) > MAX_GAME_RESULTS:
            archive_file = (
                logs_dir
                / f"game_results_archive_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
            )
            with open(archive_file, "w", encoding="utf-8") as f:
                json.dump(existing[:-MAX_GAME_RESULTS], f, indent=2, ensure_ascii=False)
            existing = existing[-MAX_GAME_RESULTS:]

        with open(results_file, "w", encoding="utf-8") as f:
            json.dump(existing, f, indent=2, ensure_ascii=False)

        self.logger.info(
            f"[GAME_RESULT] Saved structured result: {result_label} vs {opp_race} ({game_duration:.0f}s)"
        )

    # =========================================================================
    # Feature 84: Replay Auto-Organization
    # =========================================================================
    def _organize_replay(self, game_result) -> None:
        """Find the most recent .SC2Replay and copy it to an organized directory."""
        try:
            # Common replay directories
            replay_dirs = [
                Path.home() / "Documents" / "StarCraft II" / "Replays",
                Path.home() / "Documents" / "StarCraft II" / "Accounts",
                Path("replays"),
                # Bug fix #5: Removed Path(".") to avoid recursive CWD search
            ]

            recent_replay = None
            recent_time = 0

            for replay_dir in replay_dirs:
                if not replay_dir.exists():
                    continue
                # Search recursively for .SC2Replay files
                for replay_path in replay_dir.rglob("*.SC2Replay"):
                    try:
                        mtime = replay_path.stat().st_mtime
                        # Only consider replays modified in the last 5 minutes
                        if mtime > time.time() - 300 and mtime > recent_time:
                            recent_time = mtime
                            recent_replay = replay_path
                    except OSError:
                        continue

            if not recent_replay:
                return

            result_label = outcome_label(game_result)
            opp_race = "Unknown"
            try:
                if hasattr(self, "enemy_race") and self.enemy_race:
                    opp_race = str(self.enemy_race).replace("Race.", "")
            except Exception as e:
                self.logger.warning(f"[WickedZergBot] Replay opp race suppressed: {e}")

            date_str = time.strftime("%Y-%m-%d")
            timestamp_str = time.strftime("%H%M%S")

            dest_dir = Path(__file__).parent / "logs" / "replays" / date_str
            dest_dir.mkdir(parents=True, exist_ok=True)

            dest_name = f"{opp_race}_{result_label}_{timestamp_str}.SC2Replay"
            dest_path = dest_dir / dest_name

            shutil.copy2(str(recent_replay), str(dest_path))
            self.logger.info(f"[REPLAY] Organized replay: {dest_path}")

        except Exception as e:
            # Never crash the bot
            self.logger.info(
                f"[REPLAY_WARN] Replay organization failed (non-critical): {e}"
            )

    # =========================================================================
    # Feature 85: Build Order Timing Log
    # =========================================================================
    def _track_build_order(self) -> None:
        """Track key building/upgrade completions with game time."""
        if not hasattr(self, "structures"):
            return

        # Key structures to track
        key_structures = {
            "SPAWNINGPOOL",
            "LAIR",
            "HIVE",
            "ROACHWARREN",
            "BANELINGNEST",
            "HYDRALISKDEN",
            "SPIRE",
            "GREATERSPIRE",
            "INFESTATIONPIT",
            "ULTRALISKCAVERN",
            "LURKERDENMP",
            "EVOLUTIONCHAMBER",
            "NYDUSNETWORK",
            "EXTRACTOR",
            "HATCHERY",
        }

        game_time = getattr(self, "time", 0.0)

        for structure in self.structures:
            try:
                key = (structure.tag, structure.type_id)
                if key in self._tracked_structure_tags:
                    continue
                if not structure.is_ready:
                    continue

                struct_name = structure.type_id.name.upper()

                if struct_name in key_structures:
                    self._tracked_structure_tags.add(key)
                    self._build_order_log.append(
                        {
                            "structure": struct_name,
                            "game_time_seconds": round(game_time, 1),
                            "game_time_formatted": f"{int(game_time // 60)}:{int(game_time % 60):02d}",
                            "position": {
                                "x": round(structure.position.x, 1),
                                "y": round(structure.position.y, 1),
                            },
                        }
                    )

                    # Track expansions
                    if struct_name == "HATCHERY" and structure.tag not in getattr(
                        self, "_starting_base_tags", set()
                    ):
                        self._expansions_built = (
                            getattr(self, "_expansions_built", 0) + 1
                        )

            except Exception as e:
                self.logger.warning(
                    f"[WickedZergBot] Build order tracking suppressed: {e}"
                )
                continue

    def _save_build_order_log(self) -> None:
        """Save build order log to JSON at game end."""
        if not self._build_order_log:
            return

        logs_dir = Path(__file__).parent / "logs"
        logs_dir.mkdir(parents=True, exist_ok=True)

        game_id = getattr(self, "game_count", 0)
        timestamp_str = time.strftime("%Y%m%d_%H%M%S")
        filepath = logs_dir / f"build_order_{game_id}_{timestamp_str}.json"

        build_data = {
            "game_id": game_id,
            "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
            "build_order": self._build_order_log,
        }

        with open(filepath, "w", encoding="utf-8") as f:
            json.dump(build_data, f, indent=2, ensure_ascii=False)

        self.logger.info(
            f"[BUILD_ORDER] Saved {len(self._build_order_log)} entries to {filepath.name}"
        )

    # =========================================================================
    # Feature 86: Unit Lost Tracking
    # =========================================================================
    def _track_units(self) -> None:
        """Cache our unit tags for unit lost tracking and count new workers."""
        if not hasattr(self, "_known_unit_tags"):
            self._known_unit_tags = {}
        if hasattr(self, "units"):
            # Bug fix #3: Prune tags no longer in self.units to prevent unbounded growth
            current_tags = {unit.tag for unit in self.units}
            stale_tags = set(self._known_unit_tags.keys()) - current_tags
            for stale_tag in stale_tags:
                del self._known_unit_tags[stale_tag]

            for unit in self.units:
                # Bug fix #1: Check BEFORE assignment so new workers are detected
                if (
                    unit.type_id.name == "DRONE"
                    and unit.tag not in self._known_unit_tags
                ):
                    self._workers_created = getattr(self, "_workers_created", 0) + 1
                self._known_unit_tags[unit.tag] = {
                    "type": unit.type_id.name,
                    "position": {
                        "x": round(unit.position.x, 1),
                        "y": round(unit.position.y, 1),
                    },
                }

    async def on_unit_destroyed(self, unit_tag: int):
        """Track which of our units died, what type, and when."""
        try:
            # Check if the destroyed unit was one of ours by checking known tags
            # The bot framework calls this for ALL destroyed units, so we need to
            # filter for our own units only.
            game_time = getattr(self, "time", 0.0)

            # Try to find unit info from our cached data
            unit_info = None
            if hasattr(self, "_known_unit_tags") and unit_tag in self._known_unit_tags:
                unit_info = self._known_unit_tags[unit_tag]

            # If we don't have cached info, try to identify if it was ours
            # by checking if the tag was in our previous units
            if unit_info is None:
                # Fallback: we can't determine unit type without caching
                # but we still record the tag loss
                return

            self._units_lost.append(
                {
                    "unit_type": unit_info.get("type", "UNKNOWN"),
                    "game_time_seconds": round(game_time, 1),
                    "game_time_formatted": f"{int(game_time // 60)}:{int(game_time % 60):02d}",
                    "position": unit_info.get("position", None),
                }
            )
        except Exception as e:
            self.logger.warning(f"[WickedZergBot] on_unit_destroyed suppressed: {e}")

    async def on_building_construction_complete(self, unit):
        """건물 완성 이벤트 핸들러 - 종속 생산/업그레이드 트리거"""
        try:
            unit_type = unit.type_id
            game_time = getattr(self, "time", 0.0)
            self.logger.info(
                f"[BUILD_COMPLETE] {unit_type.name} at "
                f"{int(game_time // 60)}:{int(game_time % 60):02d}"
            )

            # 전략 매니저에 건물 완성 알림
            sm = getattr(self, "strategy_manager", None)
            if sm and hasattr(sm, "on_building_complete"):
                sm.on_building_complete(unit_type)

            # 경제 매니저에 해처리 완성 알림 -> 일꾼 분배
            eco = getattr(self, "economy", None)
            if eco and hasattr(eco, "on_building_complete"):
                eco.on_building_complete(unit_type)

            # Blackboard에 최신 건물 목록 업데이트
            bb = getattr(self, "blackboard", None)
            if bb:
                bb.set("last_building_complete", unit_type.name)
                bb.set("last_building_complete_time", game_time)

        except Exception as e:
            self.logger.warning(f"on_building_construction_complete error: {e}")

    async def on_upgrade_complete(self, upgrade):
        """업그레이드 완료 이벤트 핸들러 - 전략 전환 및 후속 업그레이드 트리거"""
        try:
            game_time = getattr(self, "time", 0.0)
            self.logger.info(
                f"[UPGRADE_COMPLETE] {upgrade.name} at "
                f"{int(game_time // 60)}:{int(game_time % 60):02d}"
            )

            # 전략 매니저에 업그레이드 완료 알림
            sm = getattr(self, "strategy_manager", None)
            if sm and hasattr(sm, "on_upgrade_complete"):
                sm.on_upgrade_complete(upgrade)

            # Blackboard 업데이트
            bb = getattr(self, "blackboard", None)
            if bb:
                completed = bb.get("completed_upgrades", [])
                completed.append(upgrade.name)
                bb.set("completed_upgrades", completed)

        except Exception as e:
            self.logger.warning(f"on_upgrade_complete error: {e}")

    async def on_enemy_unit_entered_vision(self, unit):
        """적 유닛 시야 진입 - 정찰 정보 업데이트 + 방어 트리거"""
        try:
            # Intel 매니저에 적 유닛 정보 전달
            intel = getattr(self, "intel", None) or getattr(self, "intel_manager", None)
            if intel and hasattr(intel, "on_enemy_spotted"):
                intel.on_enemy_spotted(unit)

            # 방어 시스템에 알림
            dc = getattr(self, "defense_coordinator", None)
            if dc and hasattr(dc, "on_enemy_spotted"):
                dc.on_enemy_spotted(unit)

            # Blackboard에 마지막 발견 적 기록
            bb = getattr(self, "blackboard", None)
            if bb:
                bb.set("last_enemy_spotted", unit.type_id.name)
                bb.set("last_enemy_spotted_pos", (unit.position.x, unit.position.y))

        except Exception as e:
            self.logger.debug(f"on_enemy_unit_entered_vision error: {e}")

    def _reset_all_managers(self):
        """* 게임 간 전체 매니저 상태 초기화 (훈련 에피소드 안정성 확보) *"""
        # ManagerFactory에 등록된 모든 매니저를 자동 리셋
        factory = getattr(self, "manager_factory", None)
        if factory and hasattr(factory, "get_all_managers"):
            for name, mgr in factory.get_all_managers().items():
                if mgr and hasattr(mgr, "reset"):
                    try:
                        mgr.reset()
                    except Exception as e:
                        self.logger.info(f"[RESET_WARN] {name}.reset() failed: {e}")

        # Factory에 포함되지 않은 매니저들 수동 리셋
        extra_reset_targets = [
            ("unit_authority", "UnitAuthority"),
            ("combat", "CombatManager"),
            ("strategy_manager", "StrategyManager"),
            ("economy", "EconomyManager"),
            ("personality", "Personality"),
            ("defeat_detection", "DefeatDetection"),
            ("defense_coordinator", "DefenseCoordinator"),
            ("overlord_safety", "OverlordSafety"),
            ("micro_v3", "MicroController"),
            ("micro", "MicroControllerLegacy"),
            ("intel", "IntelManager"),
            ("intel_manager", "IntelManager"),
            ("build_order_system", "BuildOrderSystem"),
            ("early_defense", "EarlyDefenseSystem"),
            ("early_scout", "EarlyScoutSystem"),
            ("queen_manager", "QueenManager"),
            ("creep_automation", "CreepAutomation"),
            ("aggressive_strategies", "AggressiveStrategies"),
            ("scoring_system", "ScoringSystem"),
            ("resource_manager", "ResourceManager"),
            ("awareness_engine", "AwarenessEngine"),
            ("map_memory", "MapMemory"),
            ("situational_awareness", "SituationalAwareness"),
            ("complete_destruction", "CompleteDestruction"),
            ("battle_prep", "BattlePreparation"),
        ]
        for attr, name in extra_reset_targets:
            mgr = getattr(self, attr, None)
            if mgr and hasattr(mgr, "reset"):
                try:
                    mgr.reset()
                except Exception as e:
                    self.logger.info(f"[RESET_WARN] {name}.reset() failed: {e}")

        # * 누적 가능한 dict/set/list 직접 초기화
        for attr in ["_step_integrator"]:
            if hasattr(self, attr):
                setattr(self, attr, None)

        # * 게임별 로그/통계 리스트 초기화 (#12)
        self._units_lost = []
        self._build_order_log = []
        self._workers_created = 0
        self._expansions_built = 0
        self._known_unit_tags = {}
        self._tracked_structure_tags.clear()
        self.atlas_opening = None
        self.pool_pressure = None
        self.worker_rush = WorkerRushDefense(self)
        self.eight_worker_rush = None
        self.played_opening = self.opening
        self.blackboard.clear_production_requests()

        # DataCacheManager 초기화
        if hasattr(self, "data_cache") and self.data_cache:
            if hasattr(self.data_cache, "cache"):
                self.data_cache.cache.clear()

        # * 로거 핸들러 누적 방지
        try:
            from utils.logger import reset_all_loggers

            reset_all_loggers()
        except Exception as e:
            self.logger.warning(f"[WickedZergBot] Logger reset suppressed: {e}")

        self.logger.info("[RESET] All managers reset for next episode")


# How to integrate into existing WickedZergBotPro class:
#
# 1. Integrate into existing class:
#    from bot_step_integration import BotStepIntegrator
#
#    class WickedZergBotPro(BotAI):
#        def __init__(self, ...):
#            ...
#            self._step_integrator = None
#
#        async def on_step(self, iteration: int):
#            if self._step_integrator is None:
#                self._step_integrator = BotStepIntegrator(self)
#            await self._step_integrator.on_step(iteration)
#
# 2. Or inherit this class:
#    class WickedZergBotPro(WickedZergBotProImpl):
#        # Additional methods...
