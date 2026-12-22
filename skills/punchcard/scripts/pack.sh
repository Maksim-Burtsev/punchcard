#!/usr/bin/env bash
# Build one shared evidence pack (<scratch>/pack.md) for a Punchcard review
# and print its path:
#
#   pack.sh <scratch> <base_sha> <head_sha> [--repo <repo>]
#
# Contents:
#   1. Commit list and changed files with +/- counts
#   2. Whole-function diff (git diff -W)
#   3. Repo-wide uses of changed functions, types and constants (git grep -n),
#      with test uses listed apart
#
# Every section is size-capped; every cut is announced in the file and names
# what was omitted. Read-only for the user's repository.
# Needs only git, bash 3.2+ and the base system; macOS and Linux.
set -eu

export GIT_OPTIONAL_LOCKS=0

die() { echo "pack.sh: $*" >&2; exit 1; }

[ $# -ge 3 ] || die "usage: pack.sh <scratch> <base_sha> <head_sha> [--repo <repo>]"
scratch=${1%/}
[ -n "$scratch" ] || scratch=/
base_arg=$2
head_arg=$3
repo=
shift 3
while [ $# -gt 0 ]; do
  case $1 in
    --repo) [ $# -ge 2 ] || die "missing argument for --repo"; repo=$2; shift 2 ;;
    *) die "unknown option: $1" ;;
  esac
done

if [ -z "$repo" ]; then
  if [ -d "$scratch/head" ] && git -C "$scratch/head" rev-parse --git-dir >/dev/null 2>&1; then
    repo=$scratch/head
  elif [ -f "$scratch/.punchcard-owner" ]; then
    owner=$(sed -n 's/^repo=//p' "$scratch/.punchcard-owner" | head -n 1)
    if [ -n "$owner" ] && [ -d "$owner" ] && git -C "$owner" rev-parse --git-dir >/dev/null 2>&1; then
      repo=$owner
    fi
  fi
fi
if [ -z "$repo" ]; then
  if git rev-parse --git-dir >/dev/null 2>&1; then
    repo=.
  else
    die "cannot find git repository (run after scratch.sh init or pass --repo <dir>)"
  fi
fi

base=$(git -C "$repo" rev-parse --verify "$base_arg^{commit}" 2>/dev/null) ||
  die "unknown base commit: $base_arg"
head=$(git -C "$repo" rev-parse --verify "$head_arg^{commit}" 2>/dev/null) ||
  die "unknown head commit: $head_arg"

MAX_COMMITS=${PACK_MAX_COMMITS:-50}
MAX_FILES=${PACK_MAX_FILES:-200}
MAX_FILE_DIFF_LINES=${PACK_MAX_FILE_DIFF_LINES:-500}
MAX_DIFF_LINES=${PACK_MAX_DIFF_LINES:-1600}
MAX_DIFF_BYTES=${PACK_MAX_DIFF_BYTES:-81920}
MAX_LINE_CHARS=${PACK_MAX_LINE_CHARS:-400}
MAX_SYMBOLS=${PACK_MAX_SYMBOLS:-40}
MAX_REPO_HITS=${PACK_MAX_REPO_HITS:-30}
MAX_TEST_HITS=${PACK_MAX_TEST_HITS:-20}
MAX_GREP_LINES=${PACK_MAX_GREP_LINES:-800}

mkdir -p "$scratch"
tmp=$(mktemp -d "$scratch/.pack-XXXXXX")
trap 'rm -rf "$tmp"' EXIT

out=$tmp/pack.md

{
  printf '# Punchcard evidence pack\n\n'
  printf 'Base: `%s`\nHead: `%s`\n\n' "$base" "$head"

  # 1a. Commit list
  printf '## Commits\n\n'
  git -C "$repo" -c core.quotepath=false log --no-color --format='%h %s' "$base..$head" 2>/dev/null > "$tmp/commits" || :
  awk -v max_c="$MAX_COMMITS" -v max_ch="$MAX_LINE_CHARS" '
    {
      sub(/\r$/, "")
      n++
      sha = $1
      line = $0
      if (length(line) > max_ch) {
        om = length(line) - max_ch
        line = substr(line, 1, max_ch) " ... [TRUNCATED commit subject " sha ": " om " chars cut]"
      }
      if (n <= max_c) {
        print "- " line
      } else {
        cut_n++
        cut_list = (cut_n == 1 ? sha : cut_list ", " sha)
      }
    }
    END {
      if (n == 0) print "(no commits in base..head)"
      else if (cut_n > 0) printf "[TRUNCATED commits: omitted %d older commits: %s]\n", cut_n, cut_list
    }
  ' "$tmp/commits"
  printf '\n'

  # 1b. Changed files with +/- counts (NUL-delimited for spaces, renames, deletes, binaries)
  printf '## Changed files\n\n'
  git -C "$repo" -c core.quotepath=false diff --no-color --no-ext-diff -M --name-status -z "$base" "$head" > "$tmp/ns"
  git -C "$repo" -c core.quotepath=false diff --no-color --no-ext-diff -M --numstat -z "$base" "$head" > "$tmp/nu"

  file_idx=0
  cut_files_n=0
  cut_files_names=
  exec 3<"$tmp/ns" 4<"$tmp/nu"
  while IFS= read -r -d '' st <&3 && IFS= read -r -d '' nu <&4; do
    file_idx=$((file_idx + 1))
    add=${nu%%$'\t'*}
    rest=${nu#*$'\t'}
    del=${rest%%$'\t'*}
    case $st in
      R*|C*)
        IFS= read -r -d '' oldp <&3
        IFS= read -r -d '' newp <&3
        IFS= read -r -d '' _ <&4
        IFS= read -r -d '' _ <&4
        case $st in R*) kind=renamed ;; *) kind=copied ;; esac
        label="$oldp -> $newp"
        if [ "$add" = "-" ]; then stat="binary, $kind"; else stat="+$add -$del, $kind"; fi
        entry="- \`$oldp\` -> \`$newp\` ($stat)"
        ;;
      D*)
        IFS= read -r -d '' p <&3
        label=$p
        if [ "$add" = "-" ]; then stat="binary, deleted"; else stat="+$add -$del, deleted"; fi
        entry="- \`$p\` ($stat)"
        ;;
      A*)
        IFS= read -r -d '' p <&3
        label=$p
        if [ "$add" = "-" ]; then stat="binary, added"; else stat="+$add -$del, added"; fi
        entry="- \`$p\` ($stat)"
        ;;
      *)
        IFS= read -r -d '' p <&3
        label=$p
        if [ "$add" = "-" ]; then stat="binary"; else stat="+$add -$del"; fi
        entry="- \`$p\` ($stat)"
        ;;
    esac
    if [ "$file_idx" -le "$MAX_FILES" ]; then
      printf '%s\n' "$entry"
    else
      cut_files_n=$((cut_files_n + 1))
      if [ "$cut_files_n" -eq 1 ]; then cut_files_names=$label
      else cut_files_names="$cut_files_names, $label"; fi
    fi
  done
  exec 3<&- 4<&-
  if [ "$file_idx" -eq 0 ]; then
    printf '(empty diff)\n'
  elif [ "$cut_files_n" -gt 0 ]; then
    printf '[TRUNCATED changed files: omitted %d files: %s]\n' "$cut_files_n" "$cut_files_names"
  fi
  printf '\n'
} > "$out"

# 2. Whole-function diff (git diff -W) + simultaneous extraction of changed symbols
git -C "$repo" -c core.quotepath=false diff --no-color --no-ext-diff --src-prefix=a/ --dst-prefix=b/ -M -W "$base" "$head" |
awk -v max_fl="$MAX_FILE_DIFF_LINES" \
    -v max_dl="$MAX_DIFF_LINES" \
    -v max_db="$MAX_DIFF_BYTES" \
    -v max_ch="$MAX_LINE_CHARS" \
    -v sym_file="$tmp/syms.tsv" '
  BEGIN {
    kw_str = "if else elif elsif unless until for while loop do switch match case default break continue return yield await async try catch except finally throw raise sizeof typeof alignof delete new super self Self this true false null None True False nil void bool char short int uint long float double str string String usize isize u8 u16 u32 u64 u128 i8 i16 i32 i64 i128 f32 f64 Result Option Some Err Ok Box Vec Arc Rc pub mut let var val const static fn def func function class struct enum trait interface union record type impl where mod module namespace import export from as in is not and or xor goto extern unsafe inline virtual override abstract final private protected public internal readonly declare"
    nkw = split(kw_str, kwa, " ")
    for (i = 1; i <= nkw; i++) skip_kw[kwa[i]] = 1

    dunder_str = "__init__ __new__ __del__ __repr__ __str__ __bytes__ __format__ __lt__ __le__ __eq__ __ne__ __gt__ __ge__ __hash__ __bool__ __getattr__ __getattribute__ __setattr__ __delattr__ __dir__ __get__ __set__ __delete__ __len__ __getitem__ __setitem__ __delitem__ __iter__ __reversed__ __contains__ __add__ __sub__ __mul__ __call__ __enter__ __exit__ __aenter__ __aexit__ __await__ __aiter__ __anext__"
    ndu = split(dunder_str, dua, " ")
    for (i = 1; i <= ndu; i++) is_dunder[dua[i]] = 1
  }

  function is_code_file(f,   lf) {
    if (f == "") return 0
    lf = tolower(f)
    if (lf ~ /\.(md|markdown|txt|rst|adoc|json|jsonl|yaml|yml|toml|ini|cfg|conf|csv|tsv|svg|html|htm|xml|css|scss|less|lock|sum|snap|golden|patch|diff)$/) return 0
    if (lf ~ /(^|\/)(license|licence|changelog|changes|authors|contributors|notice|readme|makefile|dockerfile)(\.[^\/]*)?$/) return 0
    return 1
  }

  function valid_sym(name) {
    if (length(name) < 3) return 0
    if (name in skip_kw) return 0
    if (name in is_dunder) return 0
    return 1
  }

  function record_sym(name, loc) {
    if (!valid_sym(name)) return
    if (!(name in sym_seen)) {
      sym_seen[name] = 1
      sym_order[++nsyms] = name
      sym_first_loc[name] = loc
      sym_locs[name] = (loc != "" ? "|" loc "|" : "")
    } else if (loc != "" && index(sym_locs[name], "|" loc "|") == 0) {
      sym_locs[name] = sym_locs[name] "|" loc "|"
      if (sym_first_loc[name] == "") sym_first_loc[name] = loc
    }
  }

  # Sets decl_name, decl_cont (1=container, 0=value/const), decl_impl (1=impl header)
  function parse_decl(code, is_top,   s, m, had_vis, id, rest) {
    decl_name = ""; decl_cont = 0; decl_impl = 0
    s = code
    sub(/^[ \t]+/, "", s)
    if (s == "") return 0
    if (s ~ /^(\/\/|\/\*|\*|--|;|"|'\''|@)/) return 0
    if (s ~ /^#/) {
      if (match(s, /^#[ \t]*define[ \t]+[A-Za-z_][A-Za-z0-9_]*/)) {
        m = substr(s, 1, RLENGTH)
        sub(/^#[ \t]*define[ \t]+/, "", m)
        decl_name = m; decl_cont = 0
        return valid_sym(decl_name)
      }
      return 0
    }

    if (in_go_const && !is_top) {
      if (match(s, /^[A-Za-z_][A-Za-z0-9_]*/) && substr(s, RLENGTH + 1) ~ /^([ \t]+[A-Za-z0-9_.*\[\]]+)?([ \t]*=|[ \t]*(\/\/.*)?$)/) {
        decl_name = substr(s, 1, RLENGTH); decl_cont = 0
        return valid_sym(decl_name)
      }
    }

    # Rust impl header: impl<...> [Trait for] Type<...>
    if (is_top && s ~ /^(unsafe[ \t]+)?impl([ \t<]|$)/) {
      m = s
      while (sub(/<[^<>]*>/, "", m)) {}
      sub(/[ \t]*(\{|where[ \t]).*$/, "", m)
      if (index(m, " for ") > 0) sub(/^.* for [ \t]*/, "", m)
      else sub(/^(unsafe[ \t]+)?impl[ \t]+/, "", m)
      sub(/^(&[ \t]*(mut[ \t]+)?|\*[ \t]*(const|mut)[ \t]+)/, "", m)
      if (match(m, /^[A-Za-z_][A-Za-z0-9_:]*/)) {
        id = substr(m, 1, RLENGTH)
        sub(/^.*::/, "", id)
        if (valid_sym(id)) { decl_name = id; decl_cont = 1; decl_impl = 1; return 1 }
      }
    }

    had_vis = (s ~ /^(pub(\([^)]*\))?|export|public|protected|private)[ \t]+/)
    m = s
    while (match(m, /^(pub(\([^)]*\))?|priv|private|protected|public|internal|export|default|async|unsafe|final|abstract|virtual|override|inline|declare|readonly|synchronized|extern([ \t]+"[^"]*")?)[ \t]+/)) {
      m = substr(m, RLENGTH + 1)
    }

    if (m ~ /^(const|static)[ \t]+/) {
      if (m ~ /^(const|static)[ \t]+(fn|unsafe|async|extern)[ \t]+/) {
        sub(/^(const|static)[ \t]+/, "", m)
        while (match(m, /^(async|unsafe|extern([ \t]+"[^"]*")?)[ \t]+/)) m = substr(m, RLENGTH + 1)
      } else {
        rest = m
        sub(/^(const|static)[ \t]+(mut[ \t]+)?/, "", rest)
        if (match(rest, /^[A-Za-z_][A-Za-z0-9_]*/)) {
          id = substr(rest, 1, RLENGTH)
          after = substr(rest, RLENGTH + 1)
          if (after ~ /^[ \t]*(:|=([^=]|$))/) {
            if (is_top || had_vis || m ~ /^static[ \t]+/ || id ~ /^[A-Z][A-Z0-9_][A-Z0-9_]+$/) {
              decl_name = id
              decl_cont = (after ~ /=>|=[ \t]*(async[ \t]+)?function([ \t*(]|$)/ ? 1 : 0)
              return valid_sym(decl_name)
            }
            return 0
          }
        }
        while (match(m, /^(const|static|final|unsigned|signed)[ \t]+/)) m = substr(m, RLENGTH + 1)
      }
    }

    if (match(m, /^fn[ \t]+[A-Za-z_][A-Za-z0-9_]*/)) {
      id = substr(m, 1, RLENGTH); sub(/^fn[ \t]+/, "", id)
      decl_name = id; decl_cont = 1; return 1
    }
    if (match(m, /^def[ \t]+(self\.)?[A-Za-z_][A-Za-z0-9_]*/)) {
      id = substr(m, 1, RLENGTH); sub(/^def[ \t]+(self\.)?/, "", id)
      decl_name = id; decl_cont = 1; return 1
    }
    if (m ~ /^func[ \t]+/) {
      rest = m; sub(/^func[ \t]+/, "", rest)
      if (rest ~ /^\(/) sub(/^\([^)]*\)[ \t]*/, "", rest)
      if (match(rest, /^[A-Za-z_][A-Za-z0-9_]*/)) {
        decl_name = substr(rest, 1, RLENGTH); decl_cont = 1; return 1
      }
    }
    if (match(m, /^function[ \t]*\*?[ \t]*[A-Za-z_][A-Za-z0-9_]*/)) {
      id = substr(m, 1, RLENGTH); sub(/^function[ \t]*\*?[ \t]*/, "", id)
      decl_name = id; decl_cont = 1; return 1
    }
    if (match(m, /^macro_rules![ \t]+[A-Za-z_][A-Za-z0-9_]*/)) {
      id = substr(m, 1, RLENGTH); sub(/^macro_rules![ \t]+/, "", id)
      decl_name = id; decl_cont = 1; return 1
    }
    if (match(m, /^(class|struct|enum|trait|interface|union|record)[ \t]+[A-Za-z_][A-Za-z0-9_]*/)) {
      id = substr(m, 1, RLENGTH); sub(/^(class|struct|enum|trait|interface|union|record)[ \t]+/, "", id)
      decl_name = id; decl_cont = 1; return valid_sym(decl_name)
    }
    if (m ~ /^type[ \t]+[A-Za-z_][A-Za-z0-9_]*([ \t<=]|$)/) {
      rest = m; sub(/^type[ \t]+/, "", rest)
      match(rest, /^[A-Za-z_][A-Za-z0-9_]*/)
      decl_name = substr(rest, 1, RLENGTH); decl_cont = 1; return valid_sym(decl_name)
    }
    if ((is_top || had_vis) && match(m, /^(var|let)[ \t]+[A-Za-z_][A-Za-z0-9_]*/)) {
      id = substr(m, 1, RLENGTH); after = substr(m, RLENGTH + 1)
      sub(/^(var|let)[ \t]+/, "", id)
      if (after ~ /^([ \t]+[A-Za-z0-9_.*\[\]<>]+)?[ \t]*=([^=]|$)/) {
        decl_name = id; decl_cont = 0; return valid_sym(decl_name)
      }
    }
    if (is_top && match(s, /^[A-Z][A-Za-z0-9_]*/)) {
      id = substr(s, 1, RLENGTH); after = substr(s, RLENGTH + 1)
      if (after ~ /^[ \t]*(:[^=]+)?=([^=]|$)/) {
        decl_name = id; decl_cont = 0; return valid_sym(decl_name)
      }
    }
    if (match(m, /^([A-Za-z0-9_<>\[\].*?]+[ \t]+)?[A-Z][A-Z0-9_][A-Z0-9_]+[ \t]*(:[^=]+)?=([^=]|$)/)) {
      rest = substr(m, 1, RLENGTH)
      sub(/[ \t]*(:[^=]+)?=.*$/, "", rest)
      sub(/^.*[ \t]/, "", rest)
      decl_name = rest; decl_cont = 0; return valid_sym(decl_name)
    }
    # Shell fn or C/C++/Java/TS method ending in { (or C/C++ top-level header before {)
    if ((m ~ /\{[ \t]*(\/\/.*)?$/ || (is_top && cur_file ~ /\.(c|h|cc|cpp|cxx|hpp)$/ && m ~ /\)[ \t]*(const)?[ \t]*$/)) &&
        m !~ /[=;]/ &&
        m !~ /^(if|else|elif|for|while|switch|match|catch|try|do|loop|unsafe|extern|impl|namespace|module|select|case|default|return|sizeof|typeof|alignof|define|ifdef|ifndef)([ \t({]|$)/) {
      rest = m
      sub(/\([^()]*\)[^{]*(\{[ \t]*(\/\/.*)?)?$/, "", rest)
      if (match(rest, /[A-Za-z_][A-Za-z0-9_]*[ \t]*$/)) {
        id = substr(rest, RSTART, RLENGTH)
        sub(/[ \t]+$/, "", id)
        decl_name = id; decl_cont = 1; return valid_sym(decl_name)
      }
    }
    return 0
  }

  function is_ctor_like(name) {
    return (name in is_dunder) || name == "constructor" || name == "new" || name == "default"
  }

  function flush_file_cut() {
    if (file_cut_lines > 0 && !total_capped) {
      emit_diff_line(sprintf("[TRUNCATED diff for %s: omitted %d lines in %s]", cur_file, file_cut_lines, cur_file), 1)
    }
    file_cut_lines = 0
  }

  function note_cut_file(label) {
    if (!file_recorded_cut && label != "") {
      file_recorded_cut = 1
      cut_files_n++
      cut_files_list = (cut_files_n == 1 ? label : cut_files_list ", " label)
    }
  }

  function emit_diff_line(line, force,   disp, om, nb) {
    disp = line
    if (length(disp) > max_ch) {
      om = length(disp) - max_ch
      disp = substr(disp, 1, max_ch) sprintf(" ... [TRUNCATED line in %s: %d chars cut]", (cur_file != "" ? cur_file : "diff"), om)
    }
    if (force) {
      print disp
      diff_lines++
      diff_bytes += length(disp) + 1
      return
    }
    if (total_capped) return
    nb = diff_bytes + length(disp) + 1
    if (diff_lines + 1 > max_dl || nb > max_db) {
      total_capped = 1
      note_cut_file(file_lines > 0 ? cur_file " (partial)" : cur_file)
      return
    }
    if (file_lines >= max_fl) {
      file_cut_lines++
      return
    }
    print disp
    file_lines++
    diff_lines++
    diff_bytes = nb
  }

  {
    raw = $0
    sub(/\r$/, "", raw)
    has_any = 1
  }

  /^diff --git / {
    flush_file_cut()
    cur_file = ""; old_file = ""; in_hunk = 0
    file_lines = 0; file_cut_lines = 0; file_recorded_cut = 0
    enc_top = ""; loc_top = ""; enc_sub = ""; loc_sub = ""; in_go_const = 0
    # Fallback path extraction for binary or mode-only diffs where a/<p> == b/<p>
    if ((length(raw) - 16) > 0 && (length(raw) - 16) % 2 == 0) {
      plen = (length(raw) - 16) / 2
      if (substr(raw, 1, 13) == "diff --git a/" && substr(raw, 14 + plen, 3) == " b/" && substr(raw, 14, plen) == substr(raw, 17 + plen)) {
        cur_file = substr(raw, 14, plen)
      }
    }
    if (total_capped && cur_file != "") note_cut_file(cur_file)
    emit_diff_line(raw, 0)
    next
  }

  !in_hunk && /^rename from / {
    old_file = substr(raw, 13)
    emit_diff_line(raw, 0)
    next
  }
  !in_hunk && /^rename to / {
    cur_file = substr(raw, 11)
    if (total_capped) note_cut_file(cur_file)
    emit_diff_line(raw, 0)
    next
  }
  !in_hunk && /^--- a\// {
    old_file = substr(raw, 7)
    sub(/\t.*$/, "", old_file)
    if (cur_file == "") cur_file = old_file
    if (total_capped) note_cut_file(cur_file)
    emit_diff_line(raw, 0)
    next
  }
  !in_hunk && /^\+\+\+ / {
    if (substr(raw, 1, 6) == "+++ b/") {
      cur_file = substr(raw, 7)
      sub(/\t.*$/, "", cur_file)
    } else if (raw ~ /^\+\+\+ \/dev\/null(\t|$)/ && old_file != "") {
      cur_file = old_file
    }
    if (total_capped) note_cut_file(cur_file)
    emit_diff_line(raw, 0)
    next
  }

  /^@@ / {
    in_hunk = 1
    enc_sub = ""; loc_sub = ""
    new_ln = 0
    if (match(raw, /\+[0-9]+/)) {
      new_ln = substr(raw, RSTART + 1, RLENGTH - 1) + 0
    }
    # Optional hunk-header context fallback
    hdr = raw
    if (sub(/^@@ [^@]+ @@ ?/, "", hdr) && hdr != "" && is_code_file(cur_file)) {
      if (parse_decl(hdr, 1) && decl_cont && !is_ctor_like(decl_name)) {
        enc_top = decl_name; loc_top = ""
      }
    }
    emit_diff_line(raw, 0)
    next
  }

  {
    emit_diff_line(raw, 0)
    if (!in_hunk || !is_code_file(cur_file)) next

    pfx = substr(raw, 1, 1)
    if (pfx == "\\") next
    code = substr(raw, 2)
    if (pfx == " " || pfx == "+") { curr_ln = new_ln; new_ln++ }
    else if (pfx == "-") { curr_ln = 0 }
    else next

    is_top = (code !~ /^[ \t]/)
    trimmed = code; sub(/^[ \t]+/, "", trimmed)

    if (is_top && trimmed ~ /^const[ \t]*\([ \t]*(\/\/.*)?$/) { in_go_const = 1 }
    else if (is_top && trimmed ~ /^\)/) { in_go_const = 0 }

    if (is_top && trimmed ~ /^\}/) {
      enc_top = ""; loc_top = ""; enc_sub = ""; loc_sub = ""
      next
    }
    if (is_top && trimmed != "" && trimmed !~ /^[\)\]\}]|^@|^#\[|^(else|elif|except|finally|catch|where)([ \t:{(]|$)/) {
      enc_sub = ""; loc_sub = ""
      if (cur_file ~ /\.pyi?$/ && trimmed !~ /^("""|'\'''\'''\'')/) { enc_top = ""; loc_top = "" }
    }

    has_decl = parse_decl(code, is_top)
    loc_here = (curr_ln > 0 ? cur_file ":" curr_ln : "")

    if (pfx == " ") {
      if (has_decl && decl_cont) {
        if (is_top) {
          if (valid_sym(decl_name)) { enc_top = decl_name; loc_top = loc_here }
          else { enc_top = ""; loc_top = "" }
          enc_sub = ""; loc_sub = ""
        } else if (!is_ctor_like(decl_name) && valid_sym(decl_name)) {
          enc_sub = decl_name; loc_sub = loc_here
        } else if (is_ctor_like(decl_name)) {
          enc_sub = ""; loc_sub = ""
        }
      }
    } else {
      # Changed line (+ or -)
      if (has_decl) {
        if (decl_cont) {
          if (is_top) {
            if (pfx == "+" && valid_sym(decl_name)) { enc_top = decl_name; loc_top = loc_here }
            else if (pfx == "+") { enc_top = ""; loc_top = "" }
            enc_sub = ""; loc_sub = ""
            if (!decl_impl) record_sym(decl_name, loc_here)
          } else {
            if (is_ctor_like(decl_name)) {
              if (pfx == "+") { enc_sub = ""; loc_sub = "" }
              if (enc_top != "") record_sym(enc_top, loc_top)
              else record_sym(decl_name, loc_here)
            } else {
              if (pfx == "+" && valid_sym(decl_name)) { enc_sub = decl_name; loc_sub = loc_here }
              record_sym(decl_name, loc_here)
            }
          }
        } else {
          if (is_top && pfx == "+") { enc_top = ""; loc_top = ""; enc_sub = ""; loc_sub = "" }
          record_sym(decl_name, loc_here)
          if (!is_top) {
            if (enc_sub != "") record_sym(enc_sub, loc_sub)
            else if (enc_top != "") record_sym(enc_top, loc_top)
          }
        }
      } else if (trimmed != "" && trimmed !~ /^(\/\/|\/\*|\*|--|;)/ && !(trimmed ~ /^#/ && trimmed !~ /^#[ \t]*define/)) {
        if (enc_sub != "") record_sym(enc_sub, loc_sub)
        else if (enc_top != "") record_sym(enc_top, loc_top)
      }
    }
  }

  END {
    flush_file_cut()
    if (!has_any) {
      print "(empty diff)"
    } else if (total_capped) {
      printf "[TRUNCATED diff: cap reached (%d lines / %d bytes); cut files: %s]\n", max_dl, max_db, cut_files_list
    }
    for (i = 1; i <= nsyms; i++) {
      nm = sym_order[i]
      printf "%s\t%s\t%s\n", nm, sym_first_loc[nm], sym_locs[nm] > sym_file
    }
    close(sym_file)
  }
' > "$tmp/diff_body"

{
  printf '## Diff (`git diff -W`)\n\n'
  if [ -s "$tmp/diff_body" ] && [ "$(cat "$tmp/diff_body")" != "(empty diff)" ]; then
    printf '````diff\n'
    cat "$tmp/diff_body"
    printf '````\n\n'
  else
    printf '(empty diff)\n\n'
  fi

  # 3. Repo-wide uses of changed functions, types and constants, tests listed apart
  printf '## Other uses of changed symbols (`git grep -n` at head)\n\n'
} >> "$out"

if [ ! -s "$tmp/syms.tsv" ]; then
  printf '(no changed functions, types, or constants detected)\n' >> "$out"
else
  # Take up to MAX_SYMBOLS for single-pass git grep; record any cut symbols
  awk -F '\t' -v max_s="$MAX_SYMBOLS" -v pat_f="$tmp/pats" -v cut_f="$tmp/cut_syms" '
    NR <= max_s { print $1 > pat_f; next }
    { cut[++n] = $1 }
    END {
      close(pat_f)
      if (n > 0) {
        s = cut[1]
        for (i = 2; i <= n; i++) s = s ", " cut[i]
        printf "[TRUNCATED symbols: omitted %d changed symbols: %s]\n", n, s > cut_f
        close(cut_f)
      }
    }
  ' "$tmp/syms.tsv"

  git -C "$repo" -c core.quotepath=false grep --no-color -n -I -w -F -f "$tmp/pats" "$head" -- > "$tmp/grep_raw" 2>/dev/null || :

  awk -v sym_tsv="$tmp/syms.tsv" \
      -v head_sha="$head" \
      -v max_s="$MAX_SYMBOLS" \
      -v max_r="$MAX_REPO_HITS" \
      -v max_t="$MAX_TEST_HITS" \
      -v max_gl="$MAX_GREP_LINES" \
      -v max_ch="$MAX_LINE_CHARS" '
    function is_test_path(p,   lp) {
      lp = tolower(p)
      if (lp ~ /(^|\/)(tests?|__tests__|specs?|testing|testdata|benches)\//) return 1
      if (lp ~ /(^|\/)test_[^\/]*$/) return 1
      if (lp ~ /(_test|\.test|\.spec)\.[^.\/]+$/) return 1
      if (lp ~ /(^|\/)conftest\.py$/) return 1
      if (p ~ /(^|\/)[A-Za-z0-9_]*(Test|Tests|Spec)\.(java|kt|scala|cs|groovy|swift)$/) return 1
      return 0
    }

    function has_word(txt, w,   pos, wl, prev_c, next_c, sub_txt, off) {
      wl = length(w)
      off = 0
      sub_txt = txt
      while ((pos = index(sub_txt, w)) > 0) {
        prev_c = (pos > 1 ? substr(sub_txt, pos - 1, 1) : "")
        next_c = substr(sub_txt, pos + wl, 1)
        if (prev_c !~ /[A-Za-z0-9_]/ && next_c !~ /[A-Za-z0-9_]/) return (off + pos)
        off += pos + wl - 1
        sub_txt = substr(sub_txt, pos + wl)
      }
      return 0
    }

    BEGIN {
      pfx = head_sha ":"
      pfx_len = length(pfx)
      while ((getline line < sym_tsv) > 0) {
        idx++
        if (idx > max_s) break
        n = split(line, f, "\t")
        nm = f[1]
        nsyms++
        syms[nsyms] = nm
        first_loc[nm] = (n >= 2 ? f[2] : "")
        def_locs[nm] = (n >= 3 ? f[3] : "")
        r_cnt[nm] = 0; t_cnt[nm] = 0
        r_cut[nm] = 0; t_cut[nm] = 0
      }
      close(sym_tsv)
    }

    {
      raw = $0
      sub(/\r$/, "", raw)
      if (substr(raw, 1, pfx_len) == pfx) hit = substr(raw, pfx_len + 1)
      else hit = raw

      if (!match(hit, /:[0-9]+:/)) next
      fpath = substr(hit, 1, RSTART - 1)
      fline = substr(hit, RSTART + 1, RLENGTH - 2)
      txt = substr(hit, RSTART + RLENGTH)
      loc_key = "|" fpath ":" fline "|"
      is_t = is_test_path(fpath)

      disp = hit
      if (length(disp) > max_ch) {
        om = length(disp) - max_ch
        disp = substr(disp, 1, max_ch) sprintf(" ... [TRUNCATED line in %s:%s: %d chars cut]", fpath, fline, om)
      }

      for (i = 1; i <= nsyms; i++) {
        nm = syms[i]
        if (def_locs[nm] != "" && index(def_locs[nm], loc_key) > 0) continue
        if (!has_word(txt, nm)) continue
        if (is_t) {
          t_cnt[nm]++
          if (t_cnt[nm] <= max_t) {
            t_hits[nm, t_cnt[nm]] = disp
          } else {
            t_cut[nm]++
            if (!t_cut_seen[nm, fpath]) {
              t_cut_seen[nm, fpath] = 1
              t_cut_files[nm] = (t_cut_files[nm] == "" ? fpath : t_cut_files[nm] ", " fpath)
            }
          }
        } else {
          r_cnt[nm]++
          if (r_cnt[nm] <= max_r) {
            r_hits[nm, r_cnt[nm]] = disp
          } else {
            r_cut[nm]++
            if (!r_cut_seen[nm, fpath]) {
              r_cut_seen[nm, fpath] = 1
              r_cut_files[nm] = (r_cut_files[nm] == "" ? fpath : r_cut_files[nm] ", " fpath)
            }
          }
        }
      }
    }

    END {
      total_gl = 0
      capped_at = 0
      for (i = 1; i <= nsyms; i++) {
        nm = syms[i]
        rn = (r_cnt[nm] < max_r ? r_cnt[nm] : max_r)
        tn = (t_cnt[nm] < max_t ? t_cnt[nm] : max_t)
        if (total_gl > 0 && total_gl + rn + tn > max_gl) {
          capped_at = i
          break
        }
        if (first_loc[nm] != "") printf "### `%s` (`%s`)\n", nm, first_loc[nm]
        else printf "### `%s`\n", nm

        print "Non-test uses:"
        if (rn == 0) {
          print "- (none)"
        } else {
          print "````text"
          for (j = 1; j <= rn; j++) {
            print r_hits[nm, j]
            total_gl++
          }
          print "````"
          if (r_cut[nm] > 0) {
            printf "[TRUNCATED non-test uses of %s: omitted %d hits in %s]\n", nm, r_cut[nm], r_cut_files[nm]
          }
        }

        print "Test uses:"
        if (tn == 0) {
          print "- (none)"
        } else {
          print "````text"
          for (j = 1; j <= tn; j++) {
            print t_hits[nm, j]
            total_gl++
          }
          print "````"
          if (t_cut[nm] > 0) {
            printf "[TRUNCATED test uses of %s: omitted %d hits in %s]\n", nm, t_cut[nm], t_cut_files[nm]
          }
        }
        print ""
      }
      if (capped_at > 0) {
        om_s = syms[capped_at]
        for (i = capped_at + 1; i <= nsyms; i++) om_s = om_s ", " syms[i]
        printf "[TRUNCATED symbol uses: reached %d-line cap; omitted symbols: %s]\n", max_gl, om_s
      }
    }
  ' "$tmp/grep_raw" >> "$out"

  if [ -f "$tmp/cut_syms" ]; then
    cat "$tmp/cut_syms" >> "$out"
  fi
fi

mv "$out" "$scratch/pack.md"
printf '%s\n' "$scratch/pack.md"
