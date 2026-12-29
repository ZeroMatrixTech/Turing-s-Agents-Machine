# SPDX-License-Identifier: AGPL-3.0-only
"""Historical simulation units. No billing; not a current pricing schedule."""
import json

OUTPUT = 512

def reserve(data):
    # Bound input by unescaped UTF-8 bytes plus template overhead; peak rate.
    return (len(data) + 32*len(json.loads(data)['messages']) + 128)*2000 + OUTPUT*8000


def cost(reply,cap=512):
    usage = reply['usage']
    p, c = usage['prompt_tokens'], usage['completion_tokens']
    hit = usage.get('prompt_cache_hit_tokens', 0)
    if not (0 <= hit <= p <= 250000 and 0 <= c <= cap):
        raise ValueError
    return dict(prompt=p, completion=c, hits=hit, peak=reply['peak'],
                estimated_nano_cny=(1000*(p-hit)+20*hit+4000*c)*(2 if reply['peak'] else 1))
