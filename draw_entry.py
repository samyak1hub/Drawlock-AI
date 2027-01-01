"""Convert known-participant table rows to the existing forecast schema."""
from datetime import date


def known_draw(rows, day, courts, rest, horizon):
    date.fromisoformat(day)
    matches=[]
    ids=set()
    for row in rows:
        key=row.get('id')
        if not isinstance(key,str) or not key.strip() or key.strip() in ids:
            raise ValueError('Match IDs must be unique and nonempty')
        key=key.strip();ids.add(key)
        discipline,stage=row.get('discipline'),row.get('round')
        if discipline not in ('MS','WS','MD','WD','XD') or stage not in ('R32','R16','QF','SF','Final'):
            raise ValueError(f'Select a supported discipline and round for {key}')
        match={'id':key,'discipline':discipline,'round':stage}
        size=1 if discipline.endswith('S') else 2
        for side in ('side_a','side_b'):
            text=row.get(side)
            if not isinstance(text,str):
                raise ValueError(f'Enter the players for {key}')
            players=[' '.join(p.lower().split()) for p in text.split('|')]
            if len(players)!=size or any(not p for p in players):
                raise ValueError(f'{key} needs {size} player(s) per side, separated by |')
            match[side]=players
        if len(set(match['side_a']+match['side_b']))!=2*size:
            raise ValueError(f'A player appears twice in {key}')
        matches.append(match)
    if not matches:
        raise ValueError('Enter at least one match')
    return {'date':day,'courts':courts,'rest':rest,'horizon':horizon,'matches':matches}
