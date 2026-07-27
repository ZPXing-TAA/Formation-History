# Full-regeneration v2 task construction

- Plan: `raise_qwen3vl_full_regen_1500_v2_20260721`
- Tasks: 1500
- Prompt groups: 192
- Max tasks per generator × prompt group: 3

| Generator | Tasks |
|---|---:|
| gen_flux1_dev_001 | 300 |
| gen_qwen_image_2512_001 | 300 |
| gen_sd35_large_001 | 300 |
| gen_sd35_medium_001 | 300 |
| gen_z_image_001 | 300 |

| Category | Tasks |
|---|---:|
| animals_and_plants | 136 |
| architecture_and_historic_sites | 412 |
| indoor_daily_scenes | 36 |
| natural_landscapes | 513 |
| night_and_low_light | 24 |
| objects_food_and_still_life | 107 |
| other_long_tail | 10 |
| people_and_public_activities | 77 |
| streets_and_urban_environments | 169 |
| transportation_and_infrastructure | 16 |

Category × generator counts are exact task-planning quotas. Cluster allocation
guides within-category diversity and remains diagnostic after image generation.
