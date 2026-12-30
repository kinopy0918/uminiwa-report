#!/bin/bash
# push の前に自動で流れる確認（~/Tools/fox-git-guard/pre-push）。1つでも落ちたら push を止める。
#   bash .fox/check.sh
# 通信なし。mini が1日に何度か live.json を自動で push するので、落ちると公開の数字の更新も止まる（隠すべき名前が出る・内訳が合わない、を止めるため）。
cd "$(dirname "$0")/.." || exit 2
export PATH="$PATH:/opt/homebrew/bin" PYTHONDONTWRITEBYTECODE=1
for c in python3 node; do command -v $c >/dev/null || { echo "${c} がありません。先に打ってください：brew install ${c}"; exit 2; }; done
python3 -m unittest tests/test_public.py || exit 1
echo "全部通った"
