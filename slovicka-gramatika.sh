#!/usr/bin/env bash
# ================================================================
# slovicka-gramatika.sh
# Přehled gramatiky cílového jazyka po kapitolách (prehledy/<kód>.md) ve čtečce
# slovicka-view.py (--prehled). Spouští se přes slovicka.sh gr [jazyk] [--z cs] [--locale X].
# Mimo grafickou relaci se přehled vypíše přes $PAGER (less).
# ================================================================

SKRIPT=$(readlink -f "${BASH_SOURCE[0]}")
readonly SKRIPT
CESTA_SLOVNIKU=$(dirname "$SKRIPT")
readonly CESTA_SLOVNIKU
# shellcheck source=spolecne.sh
source "$CESTA_SLOVNIKU/spolecne.sh" || { echo "Chybí $CESTA_SLOVNIKU/spolecne.sh" >&2; exit 1; }
trap 'rm -f "$TOKEN_SOUBOR"' EXIT

readonly ADRESAR_PREHLEDU="$CESTA_SLOVNIKU/prehledy"

_pouziti() {
    _t pomoc.pouziti "$0 gr"; echo; echo
    printf '  %-26s %s\n' \
        "--z, --from, -f X" "$(_t pomoc.z "${JAZYKY[*]}" "$ZDROJ")" \
        "--locale, -l X" "$(_t pomoc.locale "$LOCALE")"
    echo; _t pomoc.gr; echo
    exit "${1:-0}"
}

main() {
    local jazyk="" i=0 kod
    local -a args=("$@")
    while (( i < ${#args[@]} )); do
        _spolecna_volba "${args[i]}" "${args[i+1]:-}"
        kod=$?
        if (( kod == 2 )); then (( i += 2 )); continue; fi
        case "${args[i]}" in
            -h|--help) _pouziti 0 ;;
            *)
                if _je_kod "${args[i]}"; then
                    jazyk="${args[i]}"
                else
                    { _t chyba.argument "${args[i]}"; echo; } >&2
                    _pouziti 1 >&2
                fi ;;
        esac
        (( ++i ))
    done

    [[ "$ZDROJ" == "cs" ]] || _chyba "$(_t gr.neni "$(_nazev_jazyka "$ZDROJ")")"

    # Jazyky, pro které přehled existuje
    local -a dostupne=()
    local j
    for j in "${JAZYKY[@]}"; do
        [[ "$j" != "$ZDROJ" && -f "$ADRESAR_PREHLEDU/$j.md" ]] && dostupne+=("$j")
    done
    (( ${#dostupne[@]} )) || _chyba "$(_t gr.chybi): $ADRESAR_PREHLEDU"

    if [[ -z "$jazyk" ]]; then
        local -a polozky=()
        for j in "${dostupne[@]}"; do polozky+=("$(_nazev_jazyka "$j" vlajka)"); done
        jazyk=$(_volba_z "$(_vyber "$(_t vyber.jazyk)" "${polozky[@]}")" "${dostupne[@]}") || exit $?
        [[ -n "$jazyk" ]] || exit 0
    fi
    [[ -f "$ADRESAR_PREHLEDU/$jazyk.md" ]] || _chyba "$(_t gr.chybi): $ADRESAR_PREHLEDU/$jazyk.md"

    if _lze_gtk; then
        _s_tokenem setsid -f uv run --quiet --script "$VIEW_PY" --prehled "$ADRESAR_PREHLEDU/$jazyk.md" \
            --vlajka "${VLAJKY[$jazyk]}" </dev/null &>/dev/null
        echo -e "\e[0;90m$(_t okno.bezi)\e[0m"
    else
        "${PAGER:-less}" "$ADRESAR_PREHLEDU/$jazyk.md"
    fi
}

main "$@"
