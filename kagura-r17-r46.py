"""R46 Kagura R17 constrained-route engineering test.
Derive via points from actual OSM R17 topology, not guessed lat/lon.
No publication or route approval; preserve full OSRM response and OSM paths."""
import collections,gzip,heapq,json,math,pathlib,urllib.parse,urllib.request,xml.etree.ElementTree as ET
P=pathlib.Path
def met(a,b):return math.hypot((a[0]-b[0])*111200*math.cos(math.radians((a[1]+b[1])/2)),(a[1]-b[1])*111200)
def tag(e):return {t.attrib['k']:t.attrib['v'] for t in e.findall('tag')}
def bearing(a,b):return round(math.degrees(math.atan2((b[0]-a[0])*math.cos(math.radians((a[1]+b[1])/2)),b[1]-a[1]))%360)
def parse(p):
    root=ET.parse(p).getroot()
    nodes={int(e.attrib['id']):[float(e.attrib['lon']),float(e.attrib['lat'])] for e in root.findall('node')}
    adj=collections.defaultdict(list);ways={}
    for e in root.findall('way'):
        t=tag(e);i=int(e.attrib['id']);ids=[int(n.attrib['ref']) for n in e.findall('nd')]
        if '17' not in [s.strip() for s in t.get('ref','').split(';')]:continue
        if t.get('highway') not in ('trunk','primary','secondary','trunk_link','primary_link'):continue
        if any(t.get(k) in ('private','no') for k in ('access','motor_vehicle','motorcar','vehicle')):continue
        ways[i]=dict(tags=t,nodes=ids)
        for a,b in zip(ids,ids[1:]):
            if a not in nodes or b not in nodes:continue
            d=met(nodes[a],nodes[b])
            if t.get('oneway')!='-1':adj[a].append((b,d,i))
            if t.get('oneway') not in ('yes','1','true'):adj[b].append((a,d,i))
    return nodes,adj,ways
def path(adj,a,b):
    best={a:0};back={};q=[(0,a)]
    while q:
        d,u=heapq.heappop(q)
        if d!=best[u]:continue
        if u==b:break
        for v,dist,w in adj[u]:
            nd=d+dist
            if nd<best.get(v,float('inf')):best[v]=nd;back[v]=(u,w);heapq.heappush(q,(nd,v))
    if b not in best:raise ValueError('R17 topology gap')
    edges=[];v=b
    while v!=a:
        u,w=back[v];edges.append([u,v,w]);v=u
    return list(reversed(edges)),best[b]
def main():
    nodes,adj,ways=parse('data/r17.osm')
    gaps=[(300782335,8223860552),(300782388,8223860637)]
    vias=[];proof=[]
    for a,b in gaps:
        edges,d=path(adj,a,b);assert 0<d<5000 and len(edges)>=2
        dist=0;last=0;selected=[]
        for i,(u,v,w) in enumerate(edges):
            dist+=met(nodes[u],nodes[v])
            # Use interior original road nodes, spaced no more than about 250m.
            if i<len(edges)-1 and (dist-last>=200 or i==len(edges)-2):
                if v in (a,b):continue
                dest=edges[i+1][1];selected.append(dict(node=v,coord=nodes[v],bearing=bearing(nodes[v],nodes[dest]),way=w));last=dist
        assert selected
        vias.extend(selected);proof.append(dict(start=a,end=b,edges=edges,distanceM=d,selected=selected,ways={str(w):ways[w] for _,_,w in edges}))
    assert len(vias)<=30
    inputs=json.loads(P('directed-entrances-r43.json').read_text());origins=[o for o in inputs['origins'] if o['name'] in ('Nerima','Kawaguchi Nishi')]
    with gzip.open('prior/corrected-entrance-routes.json.gz','rt') as f:rows=json.load(f)['results']
    results=[]
    for o in origins:
        r=next(x for x in rows if x['origin']==o['name'] and x['parkingObject']=='w504305344' and x['status']=='reviewOnly')
        t=r['targetPoint'];assert t['nodeId']==9979819241 and t['sharedRoadNode']
        coords=[o['coord'],*[v['coord'] for v in vias],t['coord']]
        q=urllib.parse.urlencode(dict(overview='full',geometries='geojson',steps='true',annotations='nodes,distance,duration',radiuses=';'.join(['5']+['3']*len(vias)+['5']),bearings=';'.join([f"{o['bearing']},25"]+[f"{v['bearing']},45" for v in vias]+['']),continue_straight='true'))
        u='http://127.0.0.1:5000/route/v1/driving/'+';'.join(','.join(map(str,c)) for c in coords)+'?'+q
        out=dict(origin=o['name'],resortId=2,parkingObject='w504305344',target=t,viaPoints=vias,status='unknown')
        try:
            with urllib.request.urlopen(u,timeout=45) as resp:x=json.load(resp)
            assert x['code']=='Ok' and x['routes'] and len(x['waypoints'])==len(coords)
            assert all(w['distance']<=limit for w,limit in zip(x['waypoints'],[5]+[3]*len(vias)+[5]))
            rr=x['routes'][0];out.update(status='reviewOnly',response=x,seconds=rr['duration'],distanceM=rr['distance'])
            print(o['name'],rr['duration'],rr['distance'],flush=True)
        except Exception as e:out['reason']=str(e) or type(e).__name__;print(o['name'],'unknown',out['reason'],flush=True)
        results.append(out)
    P('out/r17-topology.json').write_text(json.dumps(dict(license='ODbL-1.0',credit='© OpenStreetMap contributors',status='reviewOnly',proof=proof),ensure_ascii=False,indent=2))
    with gzip.open('out/kagura-r17-routes.json.gz','wt',encoding='utf-8') as f:json.dump(dict(license='ODbL-1.0',credit='© OpenStreetMap contributors',status='reviewOnly',warning='R17-constrained candidate paths only. Full directed edge review and actual main-road adherence remain required.',results=results),f,ensure_ascii=False,separators=(',',':'))
if __name__=='__main__':main()
