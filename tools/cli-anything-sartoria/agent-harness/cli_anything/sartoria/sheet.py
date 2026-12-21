"""Atölye sheet convention. Only arithmetic on JSON values, no external modules."""
import math


def require(ok, message):
    if not ok:
        raise ValueError(message)


def fold_cut_span(p,e):
    """Katın gerçek pay uçlarını CUT üzerindeki kesintisiz ortak kenardan al."""
    (x,y),(u,v)=e['points'][0],e['points'][-1]
    length=math.hypot(u-x,v-y)
    msg=p['id']+' kumaş katı pay uçlarına kadar kesintisiz olmalı'
    require(length>0,msg)
    a,b=(u-x)/length,(v-y)/length
    def pos(q):
        dx,dy=q[0]-x,q[1]-y
        return dx*a+dy*b if abs(dy*a-dx*b)<1e-6 else None
    require(all(pos(q) is not None for q in e['points']),msg)
    # Walk both possible orientations of the closed NET contour. The endpoints
    # alone cannot rule out an intervening dart, reversal or step away from fold.
    net = p['net'][:-1]
    start = e['points'][0]
    end = e['points'][-1]
    require(net.count(start)==1 and net.count(end)==1,msg)
    first = net.index(start)
    def straight(step):
        last = 0.0
        for i in range(1,len(net)):
            q = net[(first+step*i) % len(net)]
            distance = pos(q)
            if distance is None or distance<=last or distance>length+1e-6:
                return False
            if q==end:
                return True
            last = distance
        return False
    require(straight(1) or straight(-1),msg)
    t=[pos(q) for q in p['cut']]
    seg=sorted((min(i,j),max(i,j)) for i,j in zip(t,t[1:]+t[:1])
               if i is not None and j is not None and abs(i-j)>1e-8)
    require(bool(seg),msg)
    lo,hi=seg[0]
    for start,end in seg[1:]:
        require(abs(hi-start)<1e-6,msg)
        hi=end
    require(lo<=1e-6 and hi>=length-1e-6,msg)
    return [(x+a*r,y+b*r) for r in (lo,hi)]


def geos(p):
    X=[('CUT',p['cut']),('NET',p['net']),('GRAIN',p['grain'])]
    for e in p['edges']:
        if e.get('fold'):X.append(('FOLD',fold_cut_span(p,e)))
    for m in p['marks']:
        if not m.get('text'):
            k='TURN' if m.get('role') in ('fold','Bilek katlama hattı') else 'LEFTZIP' if m.get('copyScope')=='wearer-left-only' else 'MARK'
            k={'fold_leg':'DRAPE','fold_direction':'DIRECTION','gather_control_segment':'GATHER','sewn_dart':'DART','sewn_dart_segment':'DART','baste':'BASTE'}.get(m.get('role'),k)
            X.append((k,m['points']))
    a,b=p['grain']
    th=math.atan2(b[1]-a[1],b[0]-a[0])
    for ang in [-.48,.48]:
        pt=[b[0]-4*math.cos(th+ang),b[1]-4*math.sin(th+ang)]
        X.append(('GRAIN',[pt,b]))
    return X


def layouts(d):
    if d['kind']!='elbise':return d['pieces']
    pages=[]
    for p in d['pieces']:
        face='Düz yüz yukarı' if p['id'][0]=='P' else 'Düz yüz aşağı'
        item=dict(p,face=face)
        if p['quantity']==1:
            pages.append(item)
            continue
        require(p['id'] in ('P06','L06') and p['quantity']==2 and p['mirror'],'Beklenmeyen çift')
        # These are individual printable copies only. The source pattern and counts are untouched.
        def flip(path):return [[-x,y] for x,y in path]
        base={key:item[key] for key in ('material','face')}
        for side,name in [('R','sağ'),('L','sol')]:
            transform=flip if side=='L' else lambda pts:pts
            q=dict(base,id=item['id']+'-'+side,name=item['name']+' • '+name,method='tam',quantity=1,mirror=False,
                   edges=[dict(id=e['id'],sa=e['sa'],points=transform(e['points'])) for e in item['edges']],
                   marks=[dict(m,points=transform(m['points'])) for m in item['marks']])
            for k in ('net','cut','grain'):q[k]=transform(item[k])
            pages.append(q)
    require(len(pages)==len({p['id'] for p in pages})==d['totals']['units']==16,'Pafta adedi veya kimliği')
    return pages
