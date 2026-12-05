"""Recalculate the existing parking matrix from actual directed entrance candidates.
All data are public OSM review-only; no app data or automatic approvals."""
import json,gzip,pathlib,math,urllib.parse,urllib.request
P=pathlib.Path
BASE='http://127.0.0.1:5000'
def distance(a,b):
    return math.hypot((a[0]-b[0])*111320*math.cos(math.radians((a[1]+b[1])/2)),(a[1]-b[1])*110574)
def angle(a,b):return abs((a-b+180)%360-180)
def query(o,t,alternatives):
    coords=';'.join(','.join(map(str,x)) for x in (o['coord'],t['coord']))
    q=urllib.parse.urlencode(dict(overview='full',geometries='geojson',steps='true',annotations='nodes,distance,duration' if alternatives else 'false',radiuses='5;20',bearings=f"{o['bearing']},25;",alternatives='true' if alternatives else 'false'))
    with urllib.request.urlopen(BASE+'/route/v1/driving/'+coords+'?'+q,timeout=45) as r:return json.load(r)
def check(o,t,x):
    if x.get('code')!='Ok' or not x.get('routes'):raise ValueError('no route')
    a,b=x['waypoints'];assert a['distance']<=5 and b['distance']<=20
    assert distance(a['location'],o['coord'])<=5.2 and distance(b['location'],t['coord'])<=20.2
    result=[]
    for r in x['routes']:
        first=r['legs'][0]['steps'][0]['maneuver']['bearing_after']
        assert angle(first,o['bearing'])<=25
        assert r['distance']>0 and r['duration']>0 and r['distance']/r['duration']<40
        g=r['geometry']['coordinates'];assert len(g)>=2
        margin=min(min(lon-136.8,141.3-lon,lat-34.8,38.6-lat) for lon,lat in g)
        result.append(dict(distanceM=r['distance'],seconds=r['duration'],firstBearing=first,minimumClipMarginDegrees=margin))
    return result
def main():
    inputs=json.loads(P('directed-entrances-r43.json').read_text());old=json.loads(P('prior/endpoint-topology.json').read_text());d=inputs['priorityDestination']
    assert old['license']==inputs['license']=='ODbL-1.0'
    assert len(inputs['origins'])==5 and len(old['targets'])==63
    priority=next(t for t in old['targets'] if t['objectId']==d['objectId'])
    assert priority['coord']==d['coord'] and priority['nodeId']==d['nodeId'] and priority['sharedRoadNode']
    targets=sorted(old['targets'],key=lambda t:(t['resortId']!=11,t['resortId'] not in (2,3),t['resortId'],t['objectId']))
    rows=[]
    for t in targets:
        for o in inputs['origins']:
            row=dict(origin=o['name'],entryNode=o['entryNode'],firstWay=o['firstWay'],originCoord=o['coord'],originBearing=o['bearing'],originOffsetM=o['offsetM'],resortId=t['resortId'],target=t['label'],parkingObject=t['objectId'],status='unknown')
            if t['status']!='reviewOnly':row['reason']='prior parking candidate unavailable'
            else:
                try:
                    x=query(o,t,t['resortId'] in (2,3,11))
                    stats=check(o,t,x)
                    row.update(status='reviewOnly',targetPoint=t,routeStats=stats,response=x)
                except Exception as e:row['reason']=str(e) or type(e).__name__
            rows.append(row)
            print(o['name'],t['label'],row['status'],row.get('routeStats',[row.get('reason')])[0],flush=True)
    with gzip.open('out/corrected-entrance-routes.json.gz','wt',encoding='utf-8') as f:json.dump(dict(license=inputs['license'],credit=inputs['credit'],status='reviewOnly',warning='Actual model routes, no published or approved estimates. Directions checked; road alignment, parking identity, highway-priority and winter review still required.',results=rows),f,ensure_ascii=False,separators=(',',':'))
    summary=dict(pairs=len(rows),returned=sum(r['status']=='reviewOnly' for r in rows),priorityKandatsu=sum(r['status']=='reviewOnly' and r['resortId']==11 for r in rows),approved=0)
    P('out/summary.json').write_text(json.dumps(summary,indent=2));print(summary)
if __name__=='__main__':main()
