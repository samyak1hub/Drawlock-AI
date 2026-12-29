from pathlib import Path
from collections import defaultdict
import zipfile
import pandas as pd
import numpy as np
from sklearn.linear_model import LogisticRegression, QuantileRegressor
from sklearn.metrics import log_loss, mean_absolute_error

root = Path(__file__).parent

def completed(scores):
    wins = []
    for a,b in scores:
        if pd.isna(a) and pd.isna(b):
            continue
        high,low = max(a,b),min(a,b)
        if not (pd.notna(a) and pd.notna(b) and low >= 0 and
                ((high == 21 and low <= 19) or (22 <= high <= 29 and high-low == 2)
                 or (high == 30 and low in (28,29)))):
            return 0
        wins.append(1 if a>b else 2)
    if len(wins) in (2,3) and wins.count(wins[-1])==2 and len(set(wins[:-1]))==len(wins)-1:
        return wins[-1]
    return 0

import re
import subprocess
archive=root/'research.zip'
if not archive.exists():
    subprocess.run(['curl','-fLsS','https://www.kaggle.com/api/v1/datasets/download/sahilmotyar/bwf-match-data-jan-2007-to-july-2026','-o',str(archive)],check=True)
rows=[]
with zipfile.ZipFile(archive) as z:
    data=pd.read_csv(z.open('matches.csv'))
for r in data.itertuples():
    games=r.score.split()
    if not all(re.fullmatch(r'[0-9]+-[0-9]+',g) for g in games):
        continue
    scores=[list(map(int,g.split('-'))) for g in games]
    if completed(scores)!=r.winner:
        continue
    teams=[sorted(' '.join(n.lower().split()) for n in side.split('/')) for side in (r.team1,r.team2)]
    count=1 if r.discipline.endswith('S') else 2
    players=teams[0]+teams[1]
    if any(len(t)!=count for t in teams) or len(set(players))!=2*count or '' in players:
        continue
    rows.append([r.date,r.tournament,r.discipline,r.round,*['|'.join(t) for t in teams],int(r.winner==1),int(len(scores)==3)])
w=pd.DataFrame(rows,columns=['date','edition','discipline','round','side_a','side_b','a_won','third_game']).drop_duplicates()
w.date=pd.to_datetime(w.date,format='%Y-%m-%d')
w=w.sort_values('date').reset_index(drop=True)
w['split']=np.select([w.date.dt.year<=2022,w.date.dt.year<=2024],['train','validation'],'test')
w['edition']=w.date.dt.year.astype(str)+' '+w.edition
gaps=np.zeros(len(w))
ratings=defaultdict(lambda:1500.)
# Freeze ratings at the start of each calendar day.
for day,group in w.groupby('date'):
    change=defaultdict(float)
    for r in group.itertuples():
        teams=[[(r.discipline,p) for p in s.split('|')] for s in (r.side_a,r.side_b)]
        a,b=[np.mean([ratings[k] for k in t]) for t in teams]
        gaps[r.Index]=a-b
        delta=24*(r.a_won-1/(1+10**((b-a)/400)))
        for team,sign in zip(teams,[1,-1]):
            for key in team:
                change[key]+=sign*delta
    for key,value in change.items():
        ratings[key]+=value
w['elo_gap']=gaps
w.to_csv(root/'matches.csv',index=False)
d=pd.read_csv(root/'loh.zip').drop(columns='Unnamed: 0').drop_duplicates()
d['duration_minutes']=d.match_time.map(lambda s:sum(int(v)*m for v,m in zip(s.split(':'),(60,1))))
for col in d.filter(regex='_set'):
    d[col]=pd.to_numeric(d[col],errors='coerce')
d['winner_side']=[completed([(r[f'player1_set{i}'],r[f'player2_set{i}']) for i in (1,2,3)]) for r in d.to_dict('records')]
d=d[(d.winner_side>0)&(d.duration_minutes>=10)].dropna(subset=['round']).copy()
d['split']=np.select([d.year<=2018,d.year==2019],['train','validation'],'test')
d['late_round']=d['round'].isin(['QF','SF','Final']).astype(int)
d.to_csv(root/'duration.csv',index=False)
for data in (w,d):
    print(data.groupby('split').size(),len(data))
train=w.split=='train'
val=w.split=='validation'
for target in ('a_won','third_game'):
    x=w[['elo_gap']].copy()
    if target=='third_game':
        x=x.abs()
    model=LogisticRegression().fit(x[train],w.loc[train,target])
    print(target,log_loss(w.loc[val,target],np.full(val.sum(),w.loc[train,target].mean())),log_loss(w.loc[val,target],model.predict_proba(x[val])))
train=d.split=='train'
val=d.split=='validation'
x=d[['late_round']]
y=d.duration_minutes
model=QuantileRegressor(alpha=0,solver='highs').fit(x[train],y[train])
print('duration MAE',mean_absolute_error(y[val],np.full(val.sum(),y[train].median())),mean_absolute_error(y[val],model.predict(x[val])))
print(w.groupby('discipline').size(),w.edition.nunique(),d.duration_minutes.describe())
