"""R39 focused engineering evidence. OSM France snapshot, local OSRM only.
No approvals; never guesses a missing parking/road endpoint."""
import importlib.util,json,subprocess,pathlib,re,math,collections
P=pathlib.Path
spec=importlib.util.spec_from_file_location('r38','parking-routes-r38.py');m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
TARGETS=[(2,'Kagura Mitsumata','w504305344'),(3,'Maiko named parking','n6705446731'),(11,'Kandatsu','w676535569')]
def pick(oid,nodes,ways):
    tags,nd=m.obj(oid,nodes,ways)
    if tags.get('amenity')!='parking' or tags.get('access') in ('no','private'):raise ValueError('not suitable parking object')
    picks=[]
    for nid,coord in nd[::max(1,math.ceil(len(nd)/24))]:
        try:
            x=m.nearest(coord,20);picks.append((nid not in x.get('nodes',[]),x['distance'],nid,coord,x))
        except Exception:pass
    if not picks:raise ValueError('no snap')
    _,_,nid,c,x=min(picks,key=lambda a:a[:3]);return dict(nodeId=nid,coord=c,nearest=x,tags=tags,sharedRoadNode=nid in x.get('nodes',[]))
def trace():
    nodes,ways=m.parse('data/parking-source.osm')
    origins=m.ORIGINS;results=[];wanted=set()
    for name,nid,b in origins:
        for rid,label,oid in TARGETS:
            row=dict(origin=name,originId=nid,target=label,resortId=rid,parkingObject=oid,status='unknown')
            try:
                t=pick(oid,nodes,ways);o=nodes[nid]['coord']
                x=m.get('route',[o,t['coord']],dict(overview='full',geometries='geojson',steps='true',annotations='nodes,distance,duration',radiuses='35;20',bearings=f'{b},35;'))
                r=x['routes'][0];a=r['legs'][0]['annotation'];ids=a['nodes']
                assert len(ids)>=2 and len(a['distance'])==len(ids)-1
                assert all(w['distance']<=limit for w,limit in zip(x['waypoints'],[35,20]))
                bearing=r['legs'][0]['steps'][0]['maneuver']['bearing_after'];assert m.delta(bearing,b)<=35
                pairs=[(int(u),int(v)) for u,v in zip(ids,ids[1:])];wanted.update(p for p in pairs if min(p)>0)
                row.update(status='reviewOnly',targetPoint=t,response=x,nodePairs=pairs,expectedBearing=b)
            except Exception as e:row['reason']=str(e)
            results.append(row)
    matches=collections.defaultdict(list);proc=subprocess.Popen(['osmium','cat','data/roads.osm.pbf','-f','opl'],stdout=subprocess.PIPE,text=True)
    for line in proc.stdout:
        if not line.startswith('w'):continue
        parts=line.rstrip().split(' ');nd=next((v[1:] for v in parts if v.startswith('N')),'')
        ids=[int(z[1:]) for z in nd.split(',') if z.startswith('n') and z[1:].isdigit()]
        pairs={(u,v) for u,v in zip(ids,ids[1:]) if (u,v) in wanted}|{(v,u) for u,v in zip(ids,ids[1:]) if (v,u) in wanted}
        if not pairs:continue
        tags=next((v[1:] for v in parts if v.startswith('T')),'');t=dict(p.split('=',1) for p in tags.split(',') if '=' in p)
        # Keep access-related tags verbatim (OPL escaping), not contributor account info.
        subset={k:v for k,v in t.items() if k in ('highway','name','ref','oneway','junction','access','motor_vehicle','motorcar','vehicle','surface','smoothness','toll','maxspeed','seasonal','winter_service','snowplowing','service','barrier','bridge','tunnel','construction') or ':conditional' in k}
        for u,v in pairs:matches[(u,v)].append(dict(wayId=int(parts[0][1:]),forward=(u,v) in set(zip(ids,ids[1:])),tags=subset))
    if proc.wait()!=0:raise RuntimeError('road edge scan failed')
    report=[]
    for row in results:
        if row['status']!='reviewOnly':report.append(row);continue
        pairs=row.pop('nodePairs');mapped=[matches.get(tuple(p),[]) for p in pairs];row['edgeMatches']=mapped
        row['exactMatchedPairs']=sum(bool(x) for x in mapped);row['nodePairCount']=len(pairs)
        row['unmatchedPairs']=sum(not x for x in mapped)
        row['restrictionTaggedPairs']=sum(any(any(k in w['tags'] for k in ('access:conditional','motor_vehicle:conditional','motorcar:conditional','vehicle:conditional','seasonal','winter_service','snowplowing','construction')) or any(w['tags'].get(k) in ('no','private') for k in ('access','motor_vehicle','motorcar','vehicle')) for w in x) for x in mapped)
        print(row['origin'],row['target'],row['exactMatchedPairs'],row['nodePairCount'],row['restrictionTaggedPairs'],flush=True);report.append(row)
    import gzip
    with gzip.open('out/focused-road-evidence.json.gz','wt',encoding='utf-8') as f:json.dump(dict(license='ODbL-1.0',credit='© OpenStreetMap contributors',warning='Node-pair tag evidence is not legal winter road confirmation; no approvals; gaps require review.',results=report),f,ensure_ascii=False,separators=(',',':'))
if __name__=='__main__':trace()
