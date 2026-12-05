"""Recover OSM edge evidence using six-decimal route geometry, not rounded OSRM node IDs.
No automatic approvals; all ambiguous matches retained."""
import collections,gzip,json,subprocess,pathlib,math
P=pathlib.Path
def key(c):return tuple(round(float(v)*1_000_000) for v in c)
def near_keys(c):
    x,y=key(c)
    return [(x+i,y+j) for i in (-1,0,1) for j in (-1,0,1)]
def scan(rows,pbf):
    wanted=set(); coords={}
    for r in rows:
        if r['status']!='reviewOnly':continue
        route=r['response']['routes'][0];g=route['geometry']['coordinates'];a=route['legs'][0]['annotation']
        if len(g)!=len(a['nodes']) or len(g)-1!=len(r['edgeMatches']):raise ValueError('geometry/annotation lengths')
        for i,m in enumerate(r['edgeMatches']):
            if m:continue
            k,l=key(g[i]),key(g[i+1]);wanted.add((k,l));coords[k]=g[i];coords[l]=g[i+1]
    candidates=collections.defaultdict(list);actual={}
    proc=subprocess.Popen(['osmium','cat',pbf,'-f','opl'],stdout=subprocess.PIPE,text=True)
    pairs=collections.defaultdict(set);matches=collections.defaultdict(list);prepared=False
    for line in proc.stdout:
        if line.startswith('n'):
            parts=line.rstrip().split(' ');i=int(parts[0][1:]);x=next((v[1:] for v in parts if v.startswith('x')),None);y=next((v[1:] for v in parts if v.startswith('y')),None)
            if not x or not y:continue
            c=(float(x),float(y))
            for k in near_keys(c):
                if k in coords and max(abs(a-b) for a,b in zip(c,coords[k]))<=0.00000051:
                    candidates[k].append(i);actual[i]=c
        elif line.startswith('w'):
            if not prepared:
                for k,l in wanted:
                    for u in candidates[k]:
                        for v in candidates[l]:
                            if u!=v:pairs[(u,v)].add((k,l))
                prepared=True
            parts=line.rstrip().split(' ');nd=next((v[1:] for v in parts if v.startswith('N')),'')
            ids=[int(z[1:]) for z in nd.split(',') if z.startswith('n') and z[1:].isdigit()]
            relevant=[(u,v,True,pairs[(u,v)]) for u,v in zip(ids,ids[1:]) if (u,v) in pairs]+[(v,u,False,pairs[(v,u)]) for u,v in zip(ids,ids[1:]) if (v,u) in pairs]
            if not relevant:continue
            tags=next((v[1:] for v in parts if v.startswith('T')),'');t=dict(p.split('=',1) for p in tags.split(',') if '=' in p)
            keep={k:v for k,v in t.items() if k in ('highway','name','ref','oneway','junction','access','motor_vehicle','motorcar','vehicle','surface','smoothness','toll','maxspeed','seasonal','winter_service','snowplowing','service','barrier','bridge','tunnel','construction') or ':conditional' in k}
            for u,v,forward,keys in relevant:
                for k in keys:matches[k].append(dict(wayId=int(parts[0][1:]),nodes=[u,v],forward=forward,tags=keep))
    if proc.wait():raise RuntimeError('OPL scan failed')
    out=[]
    for r in rows:
        if r['status']!='reviewOnly':continue
        route=r['response']['routes'][0];g=route['geometry']['coordinates'];a=route['legs'][0]['annotation'];recovered=[]
        for i,m in enumerate(r['edgeMatches']):
            if m:continue
            x=matches.get((key(g[i]),key(g[i+1])),[])
            unique={ (v['wayId'],tuple(v['nodes']),v['forward']):v for v in x}
            recovered.append(dict(index=i,originalNodes=a['nodes'][i:i+2],distanceM=a['distance'][i],state='uniqueCoordinateEdge' if len(unique)==1 else 'ambiguous' if unique else 'unmatched',matches=list(unique.values())))
        counts=collections.Counter(x['state'] for x in recovered)
        summary=dict(origin=r['origin'],resortId=r['resortId'],target=r['target'],originalMissing=r['unmatchedPairs'],counts=dict(counts),remainingUnresolvedM=round(sum(x['distanceM'] for x in recovered if x['state']!='uniqueCoordinateEdge'),1),recovered=recovered,approved=False)
        out.append(summary);print({k:v for k,v in summary.items() if k!='recovered'},flush=True)
    return out
if __name__=='__main__':
    with gzip.open('prior/focused-road-evidence.json.gz','rt') as f:rows=json.load(f)['results']
    out=scan(rows,'data/roads.osm.pbf')
    with gzip.open('out/coordinate-edge-recovery.json.gz','wt',encoding='utf-8') as f:json.dump(dict(license='ODbL-1.0',credit='© OpenStreetMap contributors',status='reviewOnly',results=out),f,ensure_ascii=False,separators=(',',':'))
