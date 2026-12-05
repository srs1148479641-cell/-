"""R45 independent full-coordinate road matching for two corrected origins, all available parking candidates.
The old rounded-node evidence is deliberately not used. OSM original directed ways only.
All matches retained; no automatic approval."""
import collections,gzip,json,math,pathlib,subprocess
P=pathlib.Path
def key(c):return tuple(round(float(x)*1e6) for x in c)
def met(a,b):return math.hypot((a[0]-b[0])*111200*math.cos(math.radians((a[1]+b[1])/2)),(a[1]-b[1])*111200)
def field(parts,k):return next((x[1:] for x in parts if x.startswith(k)),'')
def tags(parts):return dict(x.split('=',1) for x in field(parts,'T').split(',') if '=' in x)
def scan(rows,origins,pbf):
    coordinates={};wanted=set();firstways={o['firstWay'] for o in origins.values()}
    for row in rows:
        r=row['response']['routes'][0];g=r['geometry']['coordinates'];assert len(g)>=2
        # The first point is inside a directed entrance segment, not an OSM node.
        for u,v in zip(g[1:],g[2:]):
            k,l=key(u),key(v);coordinates[k]=u;coordinates[l]=v;wanted.add((k,l))
    candidates=collections.defaultdict(list);actual={};matches=collections.defaultdict(list);pairs=collections.defaultdict(set);first={}
    proc=subprocess.Popen(['osmium','cat',pbf,'-f','opl'],stdout=subprocess.PIPE,text=True)
    built=False
    for line in proc.stdout:
        parts=line.rstrip().split(' ')
        if line.startswith('n'):
            i=int(parts[0][1:]);x,y=field(parts,'x'),field(parts,'y')
            if not x or not y:continue
            c=(float(x),float(y));u,v=key(c)
            for a in (-1,0,1):
                for b in (-1,0,1):
                    k=(u+a,v+b)
                    if k in coordinates and max(abs(z-w) for z,w in zip(c,coordinates[k]))<=.00000051:
                        candidates[k].append(i);actual[i]=c
        elif line.startswith('w'):
            if not built:
                for k,l in wanted:
                    for u in candidates[k]:
                        for v in candidates[l]:
                            if u!=v:pairs[u,v].add((k,l))
                built=True
            i=int(parts[0][1:]);ids=[int(x[1:]) for x in field(parts,'N').split(',') if x.startswith('n') and x[1:].isdigit()]
            hits=[]
            for u,v in zip(ids,ids[1:]):
                if (u,v) in pairs:hits.append((u,v,True,pairs[u,v]))
                if (v,u) in pairs:hits.append((v,u,False,pairs[v,u]))
            if not hits and i not in firstways:continue
            t=tags(parts)
            keep={k:v for k,v in t.items() if k in ('highway','ref','name','oneway','access','motorcar','motor_vehicle','vehicle','seasonal','winter_service','snowplowing','construction','surface','junction','toll') or ':conditional' in k}
            if i in firstways:first[i]=dict(nodes=ids,tags=keep)
            for u,v,forward,keys in hits:
                for k in keys:matches[k].append(dict(wayId=i,nodes=[u,v],forward=forward,tags=keep))
    if proc.wait():raise RuntimeError('OPL scan failed')
    out=[]
    for row in rows:
        o=origins[row['origin']];r=row['response']['routes'][0];g=r['geometry']['coordinates'];ann=r['legs'][0].get('annotation',{});ds=ann.get('distance');basis='OSRM annotated segments' if ds is not None else 'approximate geometry segment distances';ds=ds if ds is not None else [met(a,b) for a,b in zip(g,g[1:])];assert len(ds)==len(g)-1;edges=[]
        f=first[o['firstWay']]
        a,b=o['segmentCoordinates'];ns=o['firstSegment']
        firstok=any([u,v]==ns for u,v in zip(f['nodes'],f['nodes'][1:])) and met(g[0],o['coord'])<.2 and met(g[1],b)<.2 and abs(met(a,g[0])+met(g[0],b)-met(a,b))<.2
        for j,(a,b,d) in enumerate(zip(g,g[1:],ds)):
            if j==0:es=[dict(wayId=o['firstWay'],nodes=ns,forward=True,tags=f['tags'],fractionalStart=True)] if firstok else []
            else:es=list({(e['wayId'],tuple(e['nodes']),e['forward']):e for e in matches.get((key(a),key(b)),[])}.values())
            edges.append(dict(index=j,distanceM=d,matches=es))
        counts=collections.Counter('unique' if len(e['matches'])==1 else 'ambiguous' if e['matches'] else 'unmatched' for e in edges)
        reverse=sum(1 for e in edges if len(e['matches'])==1 and ((e['matches'][0]['tags'].get('oneway')=='yes' and not e['matches'][0]['forward']) or (e['matches'][0]['tags'].get('oneway')=='-1' and e['matches'][0]['forward'])))
        rowout=dict(origin=row['origin'],resortId=row['resortId'],parkingObject=row['parkingObject'],counts=dict(counts),distanceBasis=basis,reverseOneWay=reverse,unresolvedM=sum(e['distanceM'] for e in edges if len(e['matches'])!=1),edges=edges,approved=False)
        print(row['origin'],dict(counts),'reverseOneWay',reverse,'unresolvedM',rowout['unresolvedM'],flush=True);out.append(rowout)
    return out
if __name__=='__main__':
    with gzip.open('prior/corrected-entrance-routes.json.gz','rt') as f:rows=[r for r in json.load(f)['results'] if r['origin'] in ('Nerima','Kawaguchi Nishi') and r['status']=='reviewOnly']
    assert len(rows)==112
    origins={o['name']:o for o in json.loads(P('entrance-segments-r44.json').read_text())['origins']}
    out=scan(rows,origins,'data/roads.osm.pbf')
    with gzip.open('out/two-origin-edges.json.gz','wt',encoding='utf-8') as f:json.dump(dict(license='ODbL-1.0',credit='© OpenStreetMap contributors',status='reviewOnly',results=out),f,ensure_ascii=False,separators=(',',':'))
