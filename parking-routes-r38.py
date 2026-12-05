"""R38 public OSM parking-boundary / road-topology engineering audit.
No automatic route approvals. Only local OSRM; no third-party routes or user data."""
import json, math, pathlib, subprocess, urllib.parse, urllib.request, xml.etree.ElementTree as ET, gzip
P=pathlib.Path
BASE='http://127.0.0.1:5000'
ORIGINS=[
 ('Nerima',7481980619,290),('Kawaguchi Nishi',2550126961,253),
 ('Yokohama station west',476499269,100),('Keihin Kawasaki',598506884,26),
 ('Chiba Kita',156303475,250)]
BOUNDS=[136.8,34.8,141.3,38.6]
def get(endpoint,coords,params):
    q=';'.join(f'{lon},{lat}' for lon,lat in coords)
    with urllib.request.urlopen(BASE+'/'+endpoint+'/v1/driving/'+q+'?'+urllib.parse.urlencode(params),timeout=45) as r:
        x=json.load(r)
    if x.get('code')!='Ok':raise ValueError(x.get('code'))
    return x
def delta(a,b):return abs((a-b+180)%360-180)
def tags(e):return {t.attrib['k']:t.attrib['v'] for t in e.findall('tag')}
def parse(path):
    root=ET.parse(path).getroot()
    nodes={int(e.attrib['id']):dict(coord=[float(e.attrib['lon']),float(e.attrib['lat'])],tags=tags(e)) for e in root.findall('node')}
    ways={int(e.attrib['id']):dict(nodes=[int(n.attrib['ref']) for n in e.findall('nd')],tags=tags(e)) for e in root.findall('way')}
    return nodes,ways
def obj(oid,nodes,ways):
    i=int(oid[1:])
    if oid[0]=='n':
        x=nodes[i];return x['tags'],[(i,x['coord'])]
    w=ways[i];return w['tags'],[(n,nodes[n]['coord']) for n in dict.fromkeys(w['nodes']) if n in nodes]
def nearest(coord,radius,bearing=None):
    p={'number':1,'radiuses':radius}
    if bearing is not None:p['bearings']=f'{bearing},35'
    x=get('nearest',[coord],p)['waypoints'][0]
    if x['distance']>radius:raise ValueError('snap radius')
    return x
def seeds():
    out=[]
    for line in P('parking-candidates-r38.txt').read_text().splitlines():
        if not line or line.startswith('#'):continue
        i,label,ids=line.split('|')
        out.extend((int(i),label,s) for s in ids.split(','))
    return out
def road_ways(pbf,ids):
    # Raw OPL provenance for only the roads touching selected OSRM endpoint nodes.
    # No reliance on rendered map or guessed highway classes.
    out=[];p=subprocess.Popen(['osmium','cat',pbf,'-f','opl'],stdout=subprocess.PIPE,text=True)
    for line in p.stdout:
        if not line.startswith('w'):continue
        parts=line.rstrip().split(' ')
        nd=next((v[1:] for v in parts if v.startswith('N')),'')
        match=sorted({int(v[1:]) for v in nd.split(',') if v.startswith('n') and v[1:].isdigit()} & ids)
        if match:
            out.append(dict(wayId=int(parts[0][1:]),matchedNodes=match,opl=line.rstrip()))
    if p.wait()!=0:raise RuntimeError('osmium road provenance scan failed')
    return out
def main():
    nodes,ways=parse('data/parking-source.osm')
    meta=dict(license='ODbL-1.0',credit='© OpenStreetMap contributors',clipBounds=BOUNDS,
      warning='All outputs are review-only candidates. Parking object identity, access, direction, winter conditions and graph clipping must be audited before publication. No route approval.')
    origins=[];targets=[];endnodes=set()
    for name,i,b in ORIGINS:
        row=dict(name=name,osm=f'https://www.openstreetmap.org/node/{i}',nodeId=i,bearing=b,status='unknown')
        try:
            row['source']=nodes[i];x=nearest(nodes[i]['coord'],35,b);row['nearest']=x
            row['status']='reviewOnly';endnodes.update(n for n in x.get('nodes',[]) if n>0)
        except Exception as e:row['reason']=str(e)
        origins.append(row)
    for rid,label,oid in seeds():
        row=dict(resortId=rid,label=label,osm='https://www.openstreetmap.org/'+('node/' if oid[0]=='n' else 'way/')+oid[1:],objectId=oid,status='unknown')
        try:
            t,nd=obj(oid,nodes,ways);row['tags']=t
            if t.get('amenity')!='parking':raise ValueError('object is not mapped parking')
            if t.get('access') in ('private','no') or t.get('motor_vehicle') in ('private','no'):raise ValueError('restricted parking tag')
            # Sample actual boundary nodes, never polygon centroid. Prefer shared
            # routable node; preserve distinct parking candidates, never silently
            # select fastest anonymous parking as resort's actual destination.
            picks=[];stride=max(1,math.ceil(len(nd)/24))
            for nid,coord in nd[::stride]:
                try:
                    x=nearest(coord,20);shared=nid in x.get('nodes',[])
                    picks.append((not shared,x['distance'],nid,coord,x))
                except Exception:pass
            if not picks:raise ValueError('no car-road snap within 20 m of mapped parking node')
            _,_,nid,coord,x=min(picks,key=lambda a:a[:3])
            row.update(nodeId=nid,coord=coord,nearest=x,sharedRoadNode=nid in x.get('nodes',[]),status='reviewOnly')
            endnodes.update(n for n in x.get('nodes',[]) if n>0)
        except Exception as e:row['reason']=str(e)
        targets.append(row)
    P('out/endpoint-topology.json').write_text(json.dumps({**meta,'origins':origins,'targets':targets},ensure_ascii=False,indent=2))
    # Preserve evidence on the actual way(s) containing nearest endpoint nodes.
    P('out/endpoint-road-ways.json').write_text(json.dumps(road_ways('data/roads.osm.pbf',endnodes),ensure_ascii=False,indent=2))
    results=[]
    for o in origins:
        for t in targets:
            row=dict(origin=o['name'],originOsm=o['osm'],target=t['label'],resortId=t['resortId'],parkingOsm=t['osm'],status='unknown')
            if o['status']!='reviewOnly' or t['status']!='reviewOnly':row['reason']='endpoint unavailable'
            else:
                try:
                    x=get('route',[o['source']['coord'],t['coord']],dict(overview='full',geometries='geojson',steps='true',radiuses='35;20',bearings=f"{o['bearing']},35;"))
                    r=x['routes'][0];w=x['waypoints'];steps=r['legs'][0]['steps'];b=steps[0]['maneuver']['bearing_after']
                    assert len(w)==2 and w[0]['distance']<=35 and w[1]['distance']<=20 and delta(b,o['bearing'])<=35
                    assert r['distance']>0 and r['duration']>0 and r['distance']/r['duration']<40
                    c=r['geometry']['coordinates']
                    edge=min(min(lon-BOUNDS[0],BOUNDS[2]-lon,lat-BOUNDS[1],BOUNDS[3]-lat) for lon,lat in c)
                    row.update(status='reviewOnly',distanceM=r['distance'],seconds=r['duration'],departureBearing=b,expectedBearing=o['bearing'],minimumClipMarginDegrees=edge,response=x)
                except Exception as e:row['reason']=str(e)
            results.append(row)
            print(row['origin'],row['target'],row['status'],row.get('seconds',row.get('reason')),flush=True)
    with gzip.open('out/parking-routes.json.gz','wt',encoding='utf-8') as f:json.dump({**meta,'results':results},f,ensure_ascii=False,separators=(',',':'))
    P('out/summary.json').write_text(json.dumps(dict(license=meta['license'],pairs=len(results),returned=sum(r['status']=='reviewOnly' for r in results),targetObjects=len(targets),targetsWithRoadSnap=sum(t['status']=='reviewOnly' for t in targets),sharedRoadNodes=sum(t.get('sharedRoadNode',False) for t in targets),approved=0),indent=2))
    print(P('out/summary.json').read_text())
if __name__=='__main__':main()
