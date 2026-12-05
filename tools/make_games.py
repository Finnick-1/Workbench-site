"""Build data/games.json: themed word searches (grouped in categories) from tools/wordsearch_terms.json.

Usage: python3 tools/make_games.py [tools/games_terms.json] [data/games.json]
Deterministic (seeded by the week label) so a rebuild gives the same puzzles.
"""
import json, random, sys, datetime

SRC = sys.argv[1] if len(sys.argv) > 1 else 'tools/games_terms.json'
OUT = sys.argv[2] if len(sys.argv) > 2 else 'data/games.json'
DIRS8 = [(0, 1), (1, 0), (1, 1), (-1, 1), (0, -1), (-1, 0), (-1, -1), (1, -1)]


def word_search(words, size, rng):
    """Place words in an N x N grid (8 directions, at least a third of them backwards or diagonal),
    then fill the gaps with letters drawn from the words themselves, so the grid gives nothing away."""
    words = sorted(set(words), key=len, reverse=True)
    hard = [(1, 1), (-1, 1), (-1, -1), (1, -1), (0, -1), (-1, 0)]       # diagonals and backwards
    for attempt in range(400):
        grid = [[''] * size for _ in range(size)]
        placed, ok = [], True
        for i, w in enumerate(words):
            dirs = hard if i % 3 != 2 else DIRS8                             # two of every three words take a hard direction
            spots = [(r, c, d) for r in range(size) for c in range(size) for d in dirs]
            rng.shuffle(spots)
            spots.sort(key=lambda t: -sum(1 for k in range(len(w)) if 0 <= t[0] + t[2][0] * k < size and 0 <= t[1] + t[2][1] * k < size and grid[t[0] + t[2][0] * k][t[1] + t[2][1] * k] == w[k]))
            done = False
            for r, c, (dr, dc) in spots:
                er, ec = r + dr * (len(w) - 1), c + dc * (len(w) - 1)
                if not (0 <= er < size and 0 <= ec < size):
                    continue
                cells = [(r + dr * k, c + dc * k) for k in range(len(w))]
                if all(grid[y][x] in ('', w[k]) for k, (y, x) in enumerate(cells)):
                    for k, (y, x) in enumerate(cells):
                        grid[y][x] = w[k]
                    placed.append({'word': w, 'row': r, 'col': c, 'dr': dr, 'dc': dc})
                    done = True
                    break
            if not done:
                ok = False
                break
        if ok:
            pool = ''.join(words)                                            # filler from the same letters: no easy giveaways
            rows = [''.join(ch or rng.choice(pool) for ch in row) for row in grid]
            return {'size': size, 'rows': rows, 'words': placed}
    raise SystemExit(f'could not place {words} in {size}x{size}')


def crossword(entries, rng, tries=400):
    """Greedy crossword: entries = [(WORD, clue, patent_id)]. Keeps the best of many random orders."""
    best = None
    for _ in range(tries):
        order = entries[:]
        rng.shuffle(order)
        order.sort(key=lambda e: -len(e[0]))          # longest first, ties shuffled
        first = order[0]
        grid = {}                                     # (r, c) -> letter
        placed = [{'word': first[0], 'clue': first[1], 'pid': first[2], 'r': 0, 'c': 0, 'dir': 'A'}]
        for i, ch in enumerate(first[0]):
            grid[(0, i)] = ch
        pending = order[1:]
        progress = True
        while pending and progress:
            progress = False
            for e in pending[:]:
                w = e[0]
                options = []
                for i, ch in enumerate(w):
                    for (r, c), g in list(grid.items()):
                        if g != ch:
                            continue
                        for d in ('A', 'D'):
                            r0, c0 = (r, c - i) if d == 'A' else (r - i, c)
                            if fits(grid, w, r0, c0, d):
                                cross = sum(1 for k in range(len(w)) if ((r0, c0 + k) if d == 'A' else (r0 + k, c0)) in grid)
                                options.append((cross, rng.random(), r0, c0, d))
                if options:
                    options.sort(reverse=True)
                    _, _, r0, c0, d = options[0]
                    for k, ch in enumerate(w):
                        grid[(r0, c0 + k) if d == 'A' else (r0 + k, c0)] = ch
                    placed.append({'word': w, 'clue': e[1], 'pid': e[2], 'r': r0, 'c': c0, 'dir': d})
                    pending.remove(e)
                    progress = True
        rs = [p[0] for p in grid]; cs = [p[1] for p in grid]
        h, wd = max(rs) - min(rs) + 1, max(cs) - min(cs) + 1
        score = (len(placed) - (2 if max(h, wd) > 17 else 0), -max(h, wd), -abs(h - wd))   # all words, but keep it phone-sized
        if best is None or score > best[0]:
            best = (score, placed, grid, min(rs), min(cs), h, wd)
    score, placed, grid, r0, c0, h, wd = best
    # Normalise to a rectangle, number the starts like a newspaper.
    rows = [''.join(grid.get((r0 + r, c0 + c), '#') for c in range(wd)) for r in range(h)]
    for p in placed:
        p['r'] -= r0; p['c'] -= c0
    starts = sorted({(p['r'], p['c']) for p in placed})
    num = {pos: i + 1 for i, pos in enumerate(starts)}
    for p in placed:
        p['n'] = num[(p['r'], p['c'])]
    across = sorted([p for p in placed if p['dir'] == 'A'], key=lambda p: p['n'])
    down = sorted([p for p in placed if p['dir'] == 'D'], key=lambda p: p['n'])
    return {'rows': rows, 'across': across, 'down': down, 'placed': len(placed), 'total': len(entries)}


def fits(grid, w, r0, c0, d):
    """A word fits if every cell is empty or the same letter, the ends are free, and it does not run alongside another word."""
    n = len(w)
    cells = [(r0, c0 + k) if d == 'A' else (r0 + k, c0) for k in range(n)]
    before = (r0, c0 - 1) if d == 'A' else (r0 - 1, c0)
    after = (r0, c0 + n) if d == 'A' else (r0 + n, c0)
    if before in grid or after in grid:
        return False
    crossed = 0
    for k, (r, c) in enumerate(cells):
        g = grid.get((r, c))
        if g is not None:
            if g != w[k]:
                return False
            crossed += 1
        else:
            side = [(r - 1, c), (r + 1, c)] if d == 'A' else [(r, c - 1), (r, c + 1)]
            if any(s in grid for s in side):
                return False
    return 0 < crossed < n


def main():
    data = json.load(open(SRC))
    pats = data['patents']
    week = datetime.date.today().isocalendar()
    label = f'{week[0]}-W{week[1]:02d}'
    rng = random.Random(label)
    titles = {p['id']: p['title'] for p in pats}
    try:                                                                 # titles for every puzzle patent, from the site rows
        import gzip
        rows = {r[0]: r[1] for r in json.load(gzip.open(OUT.replace('games.json', 'patents.json.gz')))}
    except OSError:
        rows = {}
    terms = json.load(open(SRC.replace('games_terms', 'wordsearch_terms')))
    defs = json.load(open(SRC.replace('games_terms', 'wordsearch_defs')))
    themes = terms['themes']
    titles.update({w[1]: rows[w[1]] for t in themes for w in t['words'] if w[1] in rows and w[1] not in titles})
    out = {'categories': terms.get('categories', []), 'week': label, 'generated': datetime.date.today().isoformat(), 'patents': titles, 'wordsearch': [], 'crossword': []}   # crosswords paused
    for t in themes:
        words = [w[0] for w in t['words']]
        ws = word_search(words, 14, rng)
        ws.update({'id': f'{label}-ws-{t["key"]}', 'title': t['title'], 'category': t.get('category', ''), 'blurb': t['blurb'], 'theme': t['key'],
                   'patents': sorted({w[1] for w in t['words']}, key=lambda i: [w[1] for w in t['words']].index(i)),
                   'hints': {w[0]: w[2] for w in t['words']}, 'from': {w[0]: w[1] for w in t['words']}, 'defs': {w[0]: defs.get(w[0], '') for w in t['words']}})
        back = sum(1 for w in ws['words'] if w['dr'] < 0 or w['dc'] < 0 or (w['dr'] and w['dc']))
        out['wordsearch'].append(ws)
        print(f'word search {t["key"]}: {len(words)} words, {back} diagonal or backwards')
    json.dump(out, open(OUT, 'w'), separators=(',', ':'))
    print('wrote', OUT)


if __name__ == '__main__':
    main()
