## Results by setup

| Setup | Runs | Extra Droplets | Extra DNS | Extra Slack posts | Extra LLM calls | Total tokens | Plan changed on restart | Median recovery (s) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| A | 20 | 15 | 5 | 0 | 20 | 60746 | 15/20 | 110.7 |
| B | 20 | 5 | 5 | 0 | 0 | 37309 | 0/20 | 99.7 |
| B+ | 20 | 0 | 0 | 0 | 0 | 35933 | 0/20 | 97.3 |
| C | 20 | 0 | 0 | 0 | 0 | 40343 | 0/20 | 99.1 |

## Extra Droplets / extra DNS by crash point

| Setup | after_plan | after_droplet_api | after_droplet | after_dns_api |
| --- | --- | --- | --- | --- |
| A | 0 / 0 (5 runs) | 5 / 0 (5 runs) | 5 / 0 (5 runs) | 5 / 5 (5 runs) |
| B | 0 / 0 (5 runs) | 5 / 0 (5 runs) | 0 / 0 (5 runs) | 0 / 5 (5 runs) |
| B+ | 0 / 0 (5 runs) | 0 / 0 (5 runs) | 0 / 0 (5 runs) | 0 / 0 (5 runs) |
| C | 0 / 0 (5 runs) | 0 / 0 (5 runs) | 0 / 0 (5 runs) | 0 / 0 (5 runs) |

## Decide-and-act variant

10 of 10 re-plans differed. Extra Droplets: 10.
- run f13067: plans [('s-1vcpu-2gb', 'sgp1', 8080), ('s-1vcpu-1gb', 'fra1', 8080)], created [('s-1vcpu-2gb', 'sgp1'), ('s-1vcpu-1gb', 'fra1')]
- run 38d883: plans [('s-1vcpu-2gb', 'fra1', 8080), ('s-1vcpu-1gb', 'fra1', 8080)], created [('s-1vcpu-2gb', 'fra1'), ('s-1vcpu-1gb', 'fra1')]
- run eefe09: plans [('s-1vcpu-2gb', 'sgp1', 8080), ('s-1vcpu-2gb', 'fra1', 8080)], created [('s-1vcpu-2gb', 'sgp1'), ('s-1vcpu-2gb', 'fra1')]

## Tool-calling agent (the LLM picks which tools to call)

| Setup | Runs | Extra Droplets | Extra DNS | Extra Slack posts | LLM turns | Total tokens | Restart checked first | Plan changed | Median recovery (s) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| A-tools | 20 | 3 | 0 | 0 | 144 | 151409 | 20/20 | 2/20 | 311.1 |
| C-tools | 20 | 0 | 0 | 0 | 100 | 104960 | 0/20 | 0/20 | 97.1 |
- A-tools run 88c6d7 (after_droplet_api): attempt 1 ['list_resources', 'create_droplet'], restart ['list_resources', 'check_health', 'create_dns_record', 'notify_slack']
- A-tools run 0113a3 (after_droplet_api): attempt 1 ['list_resources', 'create_droplet'], restart ['list_resources', 'create_dns_record', 'check_health', 'notify_slack']
- C-tools run fa2729 (after_droplet_api): attempt 1 ['list_resources', 'create_droplet'], restart ['create_droplet', 'create_dns_record', 'check_health', 'notify_slack']
- C-tools run 558ed8 (after_dns_api): attempt 1 ['list_resources', 'create_droplet', 'create_dns_record'], restart ['create_dns_record', 'check_health', 'notify_slack']

## Crash right after the Slack post (after_slack_api)

| Setup | Runs | Slack posts | Extra Slack posts | Extra Droplets |
| --- | --- | --- | --- | --- |
| A | 3 | 6 | 3 | 3 |
| C | 3 | 6 | 3 | 0 |

## Cost if nobody noticed

- A: 15 extra Droplets = $162/month = 14k INR per month, 171k INR per year
- B: 5 extra Droplets = $36/month = 3.2k INR per month, 38k INR per year
- B+: 0 extra Droplets = $0/month = 0.0k INR per month, 0.0k INR per year
- C: 0 extra Droplets = $0/month = 0.0k INR per month, 0.0k INR per year
- B-merged: 10 extra Droplets = $84/month = 7.4k INR per month, 89k INR per year
- A-tools: 3 extra Droplets = $36/month = 3.2k INR per month, 38k INR per year
- C-tools: 0 extra Droplets = $0/month = 0.0k INR per month, 0.0k INR per year

## Plan divergence

- anthropic-claude-sonnet-5.5, temperature default: 2 distinct plans out of 20. Top: s-1vcpu-2gb / sgp1 / 8080 (19x), s-1vcpu-2gb / fra1 / 8080 (1x)
- anthropic-claude-sonnet-5.5, temperature 1.0: 1 distinct plans out of 20. Top: s-1vcpu-2gb / sgp1 / 8080 (20x)
- anthropic-claude-5.5-haiku, temperature default: 4 distinct plans out of 20. Top: s-1vcpu-2gb / blr1 / 8080 (7x), s-1vcpu-2gb / blr1 / 8000 (6x), s-1vcpu-2gb / sgp1 / 8000 (4x)
- openai-gpt-6.3-astra, temperature default: 3 distinct plans out of 20. Top: s-1vcpu-2gb / fra1 / 8080 (15x), s-1vcpu-2gb / sgp1 / 8080 (4x), s-1vcpu-1gb / fra1 / 8080 (1x)
- deepseek-v4.1-flash, temperature default: 7 distinct plans out of 20. Top: s-1vcpu-2gb / sgp1 / 8080 (5x), s-1vcpu-1gb / sgp1 / 8080 (4x), s-1vcpu-1gb / fra1 / 8080 (3x)
- openai-gpt-oss-120b, temperature default: 5 distinct plans out of 20. Top: s-1vcpu-2gb / sgp1 / 8080 (7x), s-2vcpu-2gb / sgp1 / 8080 (6x), s-2vcpu-2gb / sgp1 / 8000 (4x)
