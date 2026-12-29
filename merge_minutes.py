import pandas as pd, zipfile
from pathlib import Path

root=Path(__file__).resolve().parent
base=pd.read_csv(root/'matches.csv')
raw=pd.read_csv(zipfile.ZipFile(root/'research.zip').open('matches.csv'))
def side(names):
    return '|'.join(sorted(' '.join(s.lower().split()) for s in names))
keys=['date','edition','discipline','round','side_a','side_b']
raw['edition']=raw.date.str[:4]+' '+raw.tournament
for i,col in enumerate(keys[-2:],1):
    raw[col]=raw['team'+str(i)].map(lambda x:side(x.split('/')))
raw=raw[keys+['score']].drop_duplicates(keys,keep=False)
df=pd.read_csv(root/'bwf_times.csv')
assert df.bwf_match_id.is_unique
timed=df.merge(raw,on=keys+['score'],validate='1:1')
print('score matched',len(timed))
merged=base.merge(timed.drop(columns='score'),on=keys+['a_won','third_game'],how='left',validate='1:1')
for c in ['duration_minutes','bwf_match_id']:
    merged[c]=merged[c].astype('Int64')
good=merged.dropna(subset=['duration_minutes'])
print(good.groupby('discipline').duration_minutes.agg(['size','min','median','max']),pd.crosstab(good.discipline,good.split),len(good),good.edition.nunique())
print(df.loc[~df.bwf_match_id.isin(good.bwf_match_id),'edition'].value_counts().head())
assert len(merged)==len(base) and good.bwf_match_id.is_unique
merged.to_csv(root/'matches_with_duration.csv',index=False)
good.to_csv(root/'timed_matches.csv',index=False)
