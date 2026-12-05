"""Build data/daily.json.gz for the Daily Word game.

Usage: python3 tools/make_daily.py
Reads tools/daily_words.json (the answers, one per day) and tools/words5.txt (allowed guesses),
and adds each answer's patent title from data/patents.json.gz.
"""
import gzip, json

d = json.load(open('tools/daily_words.json'))
titles = {r[0]: r[1] for r in json.load(gzip.open('data/patents.json.gz'))}
words = [w.strip() for w in open('tools/words5.txt') if len(w.strip()) == 5]
out = {'start': d['start'], 'answers': [[w, pid, df, titles.get(pid, '')] for w, pid, df in d['answers']], 'words': ' '.join(words)}
with gzip.open('data/daily.json.gz', 'wt') as f:
    json.dump(out, f, separators=(',', ':'))
print(f"daily word: {len(out['answers'])} answers, {len(words)} allowed guesses")
