#!/bin/sh
# 同步上游 mingforge/ios-rules 到 main（纯镜像），再合并进 my-rules（保留 custom/）
set -e
gh api -X POST repos/SylvanLee205/ios-rules/merge-upstream -f branch=main
gh api -X POST repos/SylvanLee205/ios-rules/merges -f base=my-rules -f head=main -f commit_message="chore: merge upstream main into my-rules"
echo "Done: main synced, my-rules updated."
