#!/usr/bin/env python3
"""Say whether a merge-queue entry holds no fork code.

Stdin: the GraphQL answer with the queue's entries. Argument: the entry's head
ref, `.../gh-readonly-queue/<base>/pr-<number>-<sha>`. Prints true only when
the entry is found and neither it nor one ahead of it comes from a fork;
anything unexpected prints false or fails.
"""

import json
import re
import sys


def trusted(answer, head_ref):
    number = int(re.search(r"/pr-(\d+)-[0-9a-f]+$", head_ref)[1])
    nodes = answer["data"]["repository"]["mergeQueue"]["entries"]["nodes"]
    own = [n["position"] for n in nodes if (n["pullRequest"] or {}).get("number") == number]
    if not own:
        return False
    return all((n["pullRequest"] or {}).get("isCrossRepository") is False
               for n in nodes if n["position"] <= own[0])


if __name__ == "__main__":
    print("true" if trusted(json.load(sys.stdin), sys.argv[1]) else "false")
