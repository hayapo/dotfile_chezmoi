#!/bin/bash
# Claude Code status line: line 1 = git branch + model, line 2 = context bar + session cost.
input=$(cat)

cwd=$(echo "$input" | jq -r '.workspace.current_dir // .cwd // empty')
model=$(echo "$input" | jq -r '.model.display_name // empty')
used=$(echo "$input" | jq -r '.context_window.used_percentage // empty')
cost=$(echo "$input" | jq -r '.cost.total_cost_usd // empty')

[ -z "$cwd" ] && cwd=$(pwd)

out=""

# Git branch and status (skip optional locks)
branch=$(git --no-optional-locks -C "$cwd" symbolic-ref --short HEAD 2>/dev/null \
  || git --no-optional-locks -C "$cwd" rev-parse --short HEAD 2>/dev/null)

if [ -n "$branch" ]; then
  out=$(printf '\033[1;35m%s\033[0m' "$branch")

  porcelain=$(git --no-optional-locks -C "$cwd" status --porcelain 2>/dev/null)
  if [ -n "$porcelain" ]; then
    read -r staged modified untracked renamed deleted <<EOF
$(echo "$porcelain" | awk '
  {
    x = substr($0, 1, 1); y = substr($0, 2, 1)
    if ($0 ~ /^\?\?/) { u++; next }
    if (x ~ /[MADRC]/) s++
    if (x == "R" || y == "R") r++
    if (x == "D" || y == "D") d++
    if (y == "M") m++
  }
  END { printf "%d %d %d %d %d", s, m, u, r, d }')
EOF
    marks=""
    [ "$staged" -gt 0 ] && marks="$marks$(printf '\033[32m++(%s)\033[0m' "$staged")"
    [ "$modified" -gt 0 ] && marks="${marks}🍔"
    [ "$untracked" -gt 0 ] && marks="${marks}🤷"
    [ "$renamed" -gt 0 ] && marks="${marks}👅"
    [ "$deleted" -gt 0 ] && marks="${marks}🌼"
    [ -n "$marks" ] && out="$out [$marks]"
  fi
fi

# Model name
if [ -n "$model" ]; then
  [ -n "$out" ] && out="$out $(printf '\033[2m|\033[0m')"
  out="${out:+$out }$(printf '\033[33m%s\033[0m' "$model")"
fi


bar() { # bar <pct>: 10-cell bar, green <70, yellow <90, red otherwise
  local p=$1 n i b="" c
  n=$((p / 10)); [ "$n" -gt 10 ] && n=10
  for i in 1 2 3 4 5 6 7 8 9 10; do
    if [ "$i" -le "$n" ]; then b="${b}▓"; else b="${b}░"; fi
  done
  if [ "$p" -ge 90 ]; then c=31; elif [ "$p" -ge 70 ]; then c=33; else c=32; fi
  printf '\033[%sm%s\033[0m %3s%%' "$c" "$b" "$p"
}
dim() { printf '\033[2m%s\033[0m' "$1"; }
sep=" $(dim '|') "

# Line 2: context bar and session cost
line2=""
[ -n "$used" ] && line2="$(dim 'ctx') $(bar "$(printf '%.0f' "$used")")"
[ -n "$cost" ] && line2="${line2:+$line2$sep}$(printf 'session $%.2f' "$cost")"

printf '%s\n' "$out"
[ -z "$line2" ] || printf '%s\n' "$line2"
