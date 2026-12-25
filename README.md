# x-algorithm-watch

[![CI](https://github.com/spenassatto/x-algorithm-watch/actions/workflows/ci.yml/badge.svg)](https://github.com/spenassatto/x-algorithm-watch/actions/workflows/ci.yml)

Zero-dependency Python 3.10+ CLI that snapshots and diffs ranking parameters and reply anti-spam signals in [xai-org/x-algorithm](https://github.com/xai-org/x-algorithm).

## What it tracks

The open-sourced X recommendation algorithm changes its feature-switch defaults and reply-spam heuristics over time. `x-algorithm-watch` tracks three files:

- `vm-ranker/params.rs` — ranking weights and feature-switch defaults declared with `param!(Name, Type, "switch_name", value);` (single-line and multi-line)
- `grox/core/lm/thread.py` — human-readable reply anti-spam signal labels rendered in `ThreadRenderer._render_signals`
- `grox/flows/reply_spam/task_rank_replies.py` — field names logged by `logger.*` calls

Store snapshots in a JSON state file to detect additions, removals, and value changes in cron jobs or CI.

## Quickstart

Requires Python 3.10+ and uses only the standard library.

```bash
# Run directly against the live repository on GitHub (default branch: main)
python3 x_algorithm_watch.py

# Run against a local clone
python3 x_algorithm_watch.py --repo-dir ./x-algorithm

# Track changes with a state file
python3 x_algorithm_watch.py --state .state.json --diff-only --fail-on-change
```

Install as a CLI command in editable mode:

```bash
pip install -e .
x-algorithm-watch --version
```

## CLI flags

| Flag | Description |
| --- | --- |
| `--repo-dir <path>` | Read the tracked files from a local clone instead of fetching from GitHub. |
| `--ref <branch-or-sha>` | Branch, tag, or commit SHA for live GitHub fetches (default: `main`). |
| `--state <path>` | JSON snapshot file. Creates a baseline if missing; otherwise compares and updates it. |
| `--no-save` | Compare against `--state` without writing the updated snapshot. |
| `--format md\|json` | Output format (default: `md`). |
| `--diff-only` | Show only changes instead of the full tables and lists. |
| `--fail-on-change` | Exit with code `2` if a previous snapshot existed and changes were detected. |
| `--version` | Print the version and exit. |

## Exit codes

| Code | Meaning |
| --- | --- |
| `0` | Success (baseline saved, no changes, or `--fail-on-change` not set). |
| `1` | Error (missing tracked file, invalid state JSON, network failure, etc.). |
| `2` | Changes detected relative to an existing snapshot with `--fail-on-change`. |

## How snapshots work

On the first run with `--state .state.json`, the file does not exist yet. The CLI saves the current snapshot as the baseline and reports `Baseline saved.`.

On subsequent runs, it loads the previous snapshot, compares parameters (treating numerically equal values like `7` and `7.0` as unchanged), signals, and logged fields, prints the diff, and updates the state file unless `--no-save` is passed.

## Automated Weekly Snapshots

A GitHub Actions workflow runs every Monday at 11:30 UTC to clone `xai-org/x-algorithm` and refresh `snapshots/latest.md` (human-readable report) and `snapshots/latest.json` (machine-readable baseline). When tracked values change relative to the previous snapshot, it appends a dated entry to `snapshots/CHANGELOG.md`; otherwise the changelog is left untouched. The workflow can also be triggered manually via `workflow_dispatch`.

## Running tests

```bash
python3 -m unittest discover -s tests -v
```

## Sample output

Running `python3 x_algorithm_watch.py --repo-dir ./x-algorithm --format md` against commit `303c941`:

````markdown
# x-algorithm-watch

- Source: local clone
- Commit: `303c941`

## Ranking parameters (vm-ranker/params.rs)

| Parameter | Type | Switch | Value |
| --- | --- | --- | --- |
| FavoriteWeight | f64 | `rust_home_mixer_favorite_weight` | 0.708 |
| ReplyWeight | f64 | `rust_home_mixer_reply_weight` | 5.0 |
| RetweetWeight | f64 | `rust_home_mixer_retweet_weight` | 1.0 |
| PhotoExpandWeight | f64 | `rust_home_mixer_photo_expand_weight` | 0.05 |
| VideoOpenWeight | f64 | `rust_home_mixer_video_open_weight` | 0.0 |
| ClickWeight | f64 | `rust_home_mixer_click_weight` | 0.274 |
| OpenLinkWeight | f64 | `rust_home_mixer_open_link_weight` | 0.2 |
| ProfileClickWeight | f64 | `rust_home_mixer_profile_click_weight` | 0.0 |
| VqvWeight | f64 | `rust_home_mixer_vqv_weight` | 0.0 |
| ShareWeight | f64 | `rust_home_mixer_share_weight` | 2.118 |
| ShareViaDmWeight | f64 | `rust_home_mixer_share_via_dm_weight` | 5.0 |
| ShareViaCopyLinkWeight | f64 | `rust_home_mixer_share_via_copy_link_weight` | 20.0 |
| DwellWeight | f64 | `rust_home_mixer_dwell_weight` | 0.05 |
| QuoteWeight | f64 | `rust_home_mixer_quote_weight` | 7.0 |
| QuotedClickWeight | f64 | `rust_home_mixer_quoted_click_weight` | 0.05 |
| QuotedVqvWeight | f64 | `rust_home_mixer_quoted_vqv_weight` | 0.0 |
| ContDwellTimeWeight | f64 | `rust_home_mixer_cont_dwell_time_weight` | 0.0075 |
| ContClickDwellTimeWeight | f64 | `rust_home_mixer_cont_click_dwell_time_weight` | 0.385 |
| VideoContinuationWeight | f64 | `rust_home_mixer_video_continuation_weight` | 0.005 |
| UserVideoContinuationWeight | f64 | `rust_home_mixer_user_video_continuation_weight` | 0.0 |
| ProfileVisitSecsWeight | f64 | `rust_home_mixer_profile_visit_secs_weight` | 0.01 |
| FutureTime5mWeight | f64 | `rust_home_mixer_future_time_5m_weight` | 0.000225 |
| DormantInNetworkFavoriteWeight | f64 | `rust_home_mixer_dormant_in_network_favorite_weight` | 0.0 |
| DormantInNetworkDwellWeight | f64 | `rust_home_mixer_dormant_in_network_dwell_weight` | 0.0 |
| DormantInNetworkLargeDwellWeight | f64 | `rust_home_mixer_dormant_in_network_large_dwell_weight` | 0.0 |
| DormantInNetworkLargeFavoriteWeight | f64 | `rust_home_mixer_dormant_in_network_large_favorite_weight` | 0.0 |
| DormantInNetworkRetweetWeight | f64 | `rust_home_mixer_dormant_in_network_retweet_weight` | 0.0 |
| DormantInNetworkFavoriteOrRetweetWeight | f64 | `rust_home_mixer_dormant_in_network_favorite_or_retweet_weight` | 0.0 |
| FollowAuthorWeight | f64 | `rust_home_mixer_follow_author_weight` | 4.0 |
| PostUnexploredWeight | f64 | `rust_home_mixer_post_unexplored_weight` | 0.02 |
| PostUnexploredIncludeOutOfNetwork | bool | `rust_home_mixer_post_unexplored_include_out_of_network` | true |
| PostVideoWeight | f64 | `rust_home_mixer_post_video_weight` | 25.0 |
| GrokAnalyzeWeight | f64 | `rust_home_mixer_grok_analyze_weight` | 0.0 |
| CompletionWeight | f64 | `rust_home_mixer_completion_weight` | 0.0 |
| CompletionMinVideoDurationMs | i32 | `rust_home_mixer_completion_min_video_duration_ms` | 30000 |
| NotInterestedWeight | f64 | `rust_home_mixer_not_interested_weight` | -61.8 |
| BlockAuthorWeight | f64 | `rust_home_mixer_block_author_weight` | -31.2 |
| MuteAuthorWeight | f64 | `rust_home_mixer_mute_author_weight` | -58.8 |
| ReportWeight | f64 | `rust_home_mixer_report_weight` | -234.0 |
| NotDwelledWeight | f64 | `rust_home_mixer_not_dwelled_weight` | -0.02 |
| NotDwelledPowerExponent | f64 | `rust_home_mixer_not_dwelled_power_exponent` | 0.0 |
| NotDwelledPowerOffset | f64 | `rust_home_mixer_not_dwelled_power_offset` | 0.0 |
| ValueModelMode | String | `rust_home_mixer_value_model_mode` | "weighted" |
| MultiplicativeVmEngageBias | f64 | `rust_home_mixer_multiplicative_vm_engage_bias` | 0.0 |
| MinVideoDurationMs | i32 | `rust_home_mixer_min_video_duration_ms` | 10000 |
| EnableQuotedVqvDurationCheck | bool | `rust_home_mixer_enable_quoted_vqv_duration_check` | false |
| BidirectionalFollowReplyWeightBoost | f64 | `rust_home_mixer_bidirectional_follow_reply_weight_boost` | 15.0 |
| BidirectionalFollowDwellWeightBoost | f64 | `rust_home_mixer_bidirectional_follow_dwell_weight_boost` | 0.0 |
| WeightPerturbationSigma | f64 | `rust_home_mixer_weight_perturbation_sigma` | 0.0 |
| WeightPerturbationSalt | String | `rust_home_mixer_weight_perturbation_salt` | "" |
| EnableAuthorDiversity | bool | `rust_home_mixer_enable_author_diversity` | true |
| AuthorDiversityDecay | f64 | `rust_home_mixer_author_diversity_decay` | 0.5 |
| AuthorDiversityFloor | f64 | `rust_home_mixer_author_diversity_floor` | 0.25 |
| EnableOonRescoreForInNetworkRepliesRetweets | bool | `rust_home_mixer_enable_oon_rescore_for_in_network_replies_retweets` | true |
| MultiplierPreOffset | bool | `rust_home_mixer_multiplier_pre_offset` | false |
| AuthorExplorationBonus | f64 | `rust_home_mixer_author_exploration_bonus` | 0.0 |
| TopicOonWeightFactor | f64 | `rust_home_mixer_topic_oon_weight_factor` | 0.5 |
| OonWeightFactor | f64 | `rust_home_mixer_oon_weight_factor` | 0.75 |
| OonEngagementWeightFactor | f64 | `rust_home_mixer_oon_engagement_weight_factor` | -1.0 |
| OonDwellTimeWeightFactor | f64 | `rust_home_mixer_oon_dwell_time_weight_factor` | -1.0 |
| InNetworkEngagementWeightFactor | f64 | `rust_home_mixer_in_network_engagement_weight_factor` | -1.0 |
| InNetworkDwellTimeWeightFactor | f64 | `rust_home_mixer_in_network_dwell_time_weight_factor` | -1.0 |
| NewUserAgeThresholdSecs | u64 | `rust_home_mixer_new_user_age_threshold_secs` | 0 |
| NewUserOonWeightFactor | f64 | `rust_home_mixer_new_user_oon_weight_factor` | 1e-05 |
| ComputeValueModel | bool | `rust_home_mixer_vm_ranker_compute_value_model` | true |
| DppEnabled | bool | `rust_home_mixer_vm_ranker_dpp_enabled` | true |
| TopicDppEnabled | bool | `rust_home_mixer_vm_ranker_topic_dpp_enabled` | false |
| DppTheta | f64 | `rust_home_mixer_vm_ranker_dpp_theta` | 0.65 |
| DppMaxSelectedRank | u32 | `rust_home_mixer_vm_ranker_dpp_max_selected_rank` | 150 |
| DppGreedyOrder | bool | `rust_home_mixer_vm_ranker_dpp_greedy_order` | false |
| DppWindow | u32 | `rust_home_mixer_vm_ranker_dpp_window` | 0 |
| DppWindowHalfDistance | f64 | `rust_home_mixer_vm_ranker_dpp_window_half_distance` | 2.5 |
| DppWindowSidLambda | f64 | `rust_home_mixer_vm_ranker_dpp_window_sid_lambda` | 0.5 |
| ExcludeIneligibleEngagementHeads | bool | `rust_home_mixer_vm_ranker_exclude_ineligible_engagement_heads` | true |
| ContentDedupEnabled | bool | `rust_home_mixer_vm_ranker_content_dedup_enabled` | true |
| ContentDedupUseMd5 | bool | `rust_home_mixer_vm_ranker_content_dedup_use_md5` | true |
| UserDebiasEnabled | bool | `rust_home_mixer_vm_ranker_user_debias_enabled` | true |
| UserDebiasAlpha | f64 | `rust_home_mixer_vm_ranker_user_debias_alpha` | 1.0 |
| UserDebiasClipLogit | f64 | `rust_home_mixer_vm_ranker_user_debias_clip_logit` | 1.0 |
| UserDebiasHeads | String | `rust_home_mixer_vm_ranker_user_debias_heads` | "fav,reply,retweet,quote,click,share,share_copylink,share_dm" |
| UserDebiasHeadAlpha | String | `rust_home_mixer_vm_ranker_user_debias_head_alpha` | "" |
| UserDebiasHeadClipLogit | String | `rust_home_mixer_vm_ranker_user_debias_head_clip_logit` | "" |
| UserDebiasMaxArtifactAgeSecs | f64 | `rust_home_mixer_vm_ranker_user_debias_max_artifact_age_secs` | 86400.0 |
| UserDebiasUseAltArtifact | bool | `rust_home_mixer_vm_ranker_user_debias_use_alt_artifact` | false |
| NegativityDemotionEnabled | bool | `rust_home_mixer_vm_ranker_negativity_demotion_enabled` | false |
| NegativityDemotionMultiplier | f64 | `rust_home_mixer_vm_ranker_negativity_demotion_multiplier` | 0.3 |
| NegativityDemotionRepostLikeRatio | f64 | `rust_home_mixer_vm_ranker_negativity_demotion_repost_like_ratio` | 0.07 |
| NegativityDemotionMinLikes | u32 | `rust_home_mixer_vm_ranker_negativity_demotion_min_likes` | 50 |
| NegativityDemotionRequireBoth | bool | `rust_home_mixer_vm_ranker_negativity_demotion_require_both` | false |
| NegativityDemotionOpenLinkRatio | f64 | `rust_home_mixer_vm_ranker_negativity_demotion_open_link_ratio` | 1.5 |
| NegativityDemotionReferenceSize | u32 | `rust_home_mixer_vm_ranker_negativity_demotion_reference_size` | 35 |
| CriticWeight | f64 | `rust_home_mixer_vm_ranker_critic_weight` | 0.0 |
| CriticPoolTopK | u32 | `rust_home_mixer_vm_ranker_critic_pool_top_k` | 200 |

## Reply anti-spam signals (grox/core/lm/thread.py)

- Has Missing Client Events
- TFE Top Country
- Account Language
- Num Replies Last 24 Hours
- Follower Count
- Has Risky User Safety Label
- Num Legit Blocks Received Last 24 Hours
- Reply Was Pasted

## Logged reply-spam fields (grox/flows/reply_spam/task_rank_replies.py)

- `is_pasted`
- `user_agent`
- `composition_source`
- `app_attestation_status`
- `has_risky_user_safety_label`
- `num_legit_blocks_received_last_24hrs`
````

## License

MIT. See [LICENSE](LICENSE).
