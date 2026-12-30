"""Curated page retrieval evaluation against the local BWF laws PDF."""
import json
from pathlib import Path
import fitz
from rules_agent import BOOK, SOURCE, retrieve_rules

ROOT = Path(__file__).parent
# Page labels were checked against the source PDF. Two phrasings per fact.
FACTS = [
 (6, 'Where must the server and receiver stand?', 'diagonally opposite service courts'),
 (6, 'Can a server add spin when releasing the shuttle?', 'release the shuttle without adding spin'),
 (6, 'How high may the shuttle be at service?', 'below 1.15 metres'),
 (6, 'Must both feet stay stationary at service?', 'both feet of the server and the receiver'),
 (7, 'Which singles service court is used on an odd score?', 'left service courts when the server has scored an odd'),
 (7, 'What happens if the singles receiver wins a rally?', 'receiver shall then become the new server'),
 (7, 'Where does the serving side serve in doubles on an even score?', 'right service court when the serving side has not scored'),
 (7, 'Do doubles players change service courts after each point?', 'players shall not change their respective service courts'),
 (8, 'Who serves after the initial server in doubles?', 'partner of the initial receiver'),
 (8, 'What happens after a service court error?', 'service court error is discovered'),
 (8, 'Is a shuttle landing outside the court a fault?', 'lands outside the boundaries of the court'),
 (8, 'Is a shuttle touching the ceiling a fault?', 'touches the ceiling or side walls'),
 (9, 'Is touching the net with a racket a fault?', 'touches the net or its supports with racket'),
 (9, 'Can a player deliberately distract an opponent by shouting?', 'deliberately distracts an opponent'),
 (9, 'Is hitting the shuttle twice in succession a fault?', 'hit twice in succession by the same player'),
 (10, 'What happens to the score after a let?', 'play since the last service shall not count'),
 (10, 'How long is the interval when the leading score reaches 11?', 'not exceeding 60 seconds during each game'),
 (10, 'How long is the interval between games?', 'not exceeding 120 seconds between the first and second game'),
 (11, 'May a player leave court without umpire permission?', 'No player shall leave the court during a match'),
 (12, 'What does a line judge indicate?', 'line judge shall indicate whether a shuttle landed'),
]
PARAPHRASES = [
 'Explain the rule about {topic}', 'What do the badminton laws say about {topic}?'
]
TOPICS = ['server and receiver court positions', 'spin on shuttle release', 'service shuttle height',
          'stationary feet during service', 'odd score singles serving position', 'receiver wins singles rally',
          'even score doubles serving position', 'changing service courts in doubles',
          'doubles service sequence after initial server', 'correcting a wrong service court',
          'out of bounds shuttle', 'shuttle touching ceiling', 'racket touching net',
          'shouting to distract opponent', 'same player hitting twice', 'let and score',
          'interval at eleven points', 'break between games', 'leaving court during match', 'line judge call']


def run():
    with fitz.open(BOOK) as pdf:
        pages = [p.get_text().strip() for p in pdf]
    rows = []
    for (page, question, evidence), topic in zip(FACTS, TOPICS):
        assert evidence.lower() in " ".join(pages[page-1].lower().split()), (page, evidence)
        for query in (question, PARAPHRASES[1].format(topic=topic)):
            retrieved = retrieve_rules(query)
            pages_found = [c['page'] for c in retrieved]
            source_valid = all(c['url'] == SOURCE and c['text'] == pages[c['page']-1] for c in retrieved)
            rows.append(dict(query=query, expected_page=page, pages=pages_found,
                             hit_at_1=bool(pages_found and pages_found[0] == page),
                             hit_at_3=page in pages_found, source_valid=source_valid))
    return dict(total=len(rows), hit_at_1=sum(r['hit_at_1'] for r in rows),
                hit_at_3=sum(r['hit_at_3'] for r in rows),
                source_valid=all(r['source_valid'] for r in rows), cases=rows,
                note='Curated same-document questions, 20 facts with two phrasings each. Page recall only; no LLM answer evaluation.')


if __name__ == '__main__':
    report = run()
    (ROOT/'rag_eval_results.json').write_text(json.dumps(report, indent=2)+'\n')
    print({k: report[k] for k in ('total','hit_at_1','hit_at_3','source_valid')})
