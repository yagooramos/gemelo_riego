"""Recorte del terreno para la maqueta editable de una finca."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime,timezone
from io import BytesIO
import math

from finca import coord,numero,superficie
from terreno_local import LOCAL
import terreno

R=6378137
FUENTES = {
    "ign": ("IGN_MDT05", "IGN MDT05 · estimada", "CC BY 4.0 IGN / SCNE"),
    "global": ("MAPTERHORN", "Mapterhorn · estimada", "© Mapterhorn y sus fuentes"),
    "sintetico": ("LOCAL", "Relieve sintético de demostración", "Generado por el proyecto"),
}


def marco_local(limite):
    lon0=(min(c[0] for c in limite)+max(c[0] for c in limite))/2
    lat0=(min(c[1] for c in limite)+max(c[1] for c in limite))/2
    return {"origen":[lon0,lat0],"escala":math.cos(math.radians(lat0)),
            "x0":R*math.radians(lon0),"y0":R*math.log(math.tan(math.pi/4+math.radians(lat0)/2))}


def a_local(c,m):
    x=R*math.radians(c[0]);y=R*math.log(math.tan(math.pi/4+math.radians(c[1])/2))
    return [(x-m["x0"])*m["escala"],-(y-m["y0"])*m["escala"]]


def a_geografica(x,z,m):
    return [math.degrees((m["x0"]+x/m["escala"])/R),
            math.degrees(2*math.atan(math.exp((m["y0"]-z/m["escala"])/R))-math.pi/2)]


def contorno_simple(poly):
    if poly[0]==poly[-1]:poly=poly[:-1]
    def cross(a,b,c):return (b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0])
    def on(p,a,b):return abs(cross(a,b,p))<1e-7 and min(a[0],b[0])-1e-7<=p[0]<=max(a[0],b[0])+1e-7 and min(a[1],b[1])-1e-7<=p[1]<=max(a[1],b[1])+1e-7
    for i in range(len(poly)):
        a,b=poly[i],poly[(i+1)%len(poly)]
        for j in range(i+1,len(poly)):
            if j==i+1 or i==0 and j==len(poly)-1:continue
            c,d=poly[j],poly[(j+1)%len(poly)]
            if cross(a,b,c)*cross(a,b,d)<0 and cross(c,d,a)*cross(c,d,b)<0 or any((on(a,c,d),on(b,c,d),on(c,a,b),on(d,a,b))):
                return False
    return True


def _grupo_ign(items,key):
    import rasterio
    from pyproj import Transformer
    path=terreno.mdt_ign(*key)
    with rasterio.open(path) as ds:
        tx=Transformer.from_crs("EPSG:4326",ds.crs,always_xy=True)
        xy=[tx.transform(*c) for _,c in items]
        values=[]
        for (index,_),v,(x,y) in zip(items,ds.sample(xy,masked=True),xy):
            value=v[0]
            valid=ds.bounds.left<=x<ds.bounds.right and ds.bounds.bottom<y<=ds.bounds.top and not getattr(value,"mask",False) and math.isfinite(float(value)) and -500<=float(value)<=9000
            values.append((index,round(float(value),3) if valid else None))
    return values


def _tesela_punto(c):
    n=2**14
    fx=(c[0]+180)/360*n
    fy=(1-math.asinh(math.tan(math.radians(c[1])))/math.pi)/2*n
    return min(n-1,math.floor(fx)),min(n-1,math.floor(fy)),fx,fy


def _grupo_global(items,key):
    from PIL import Image
    im=Image.open(BytesIO(terreno.tesela(14,*key))).convert("RGB")
    values=[]
    for index,c in items:
        x,y,fx,fy=_tesela_punto(c)
        px=min(im.width-1,max(0,int((fx-x)*im.width)))
        py=min(im.height-1,max(0,int((fy-y)*im.height)))
        r,g,b=im.getpixel((px,py));value=r*256+g+b/256-32768
        values.append((index,round(value,3) if -500<=value<=9000 else None))
    return values


def muestrear(puntos,proveedor):
    if proveedor == "sintetico":
        return [terreno.elevacion_sintetica(*punto) for punto in puntos], []
    groups={}
    for index,c in enumerate(puntos):
        key=(math.floor(c[0]*100),math.floor(c[1]*100)) if proveedor=="ign" else _tesela_punto(c)[:2]
        groups.setdefault(key,[]).append((index,c))
    if len(groups)>25:
        raise ValueError("El recorte abarca demasiadas áreas de terreno. Delimita una finca más pequeña o elige la fuente global")
    values=[None]*len(puntos);errors=[]
    def get(item):
        key,items=item
        try:
            return (_grupo_ign(items,key) if proveedor=="ign" else _grupo_global(items,key)),None
        except Exception as error:
            return [],str(error)[:160]
    with ThreadPoolExecutor(max_workers=4) as pool:
        for result,error in pool.map(get,groups.items()):
            for index,v in result:values[index]=v
            if error:errors.append(error)
    return values,errors


def generar(proyecto,proveedor="ign",resolucion=33):
    from finca import validar_proyecto
    p=validar_proyecto(proyecto)
    if p["sistema_coordenadas"] == LOCAL:
        raise ValueError("El terreno en metros se genera desde las cotas de sus bloques")
    if proveedor not in FUENTES or resolucion not in (17,33,65):
        raise ValueError("Fuente o resolución de maqueta no válida")
    limite=p["limite"]
    if len(limite)<3 or superficie(limite)<1:
        raise ValueError("Marca primero el contorno de la finca, con al menos tres puntos y 1 m²")
    contexto=limite+[n["coordenadas"] for n in p["nodos"]]+[c for n in p["nodos"] for c in n.get("poligono",[])]+[c for t in p["tuberias"] for c in t["coordenadas"]]
    m=marco_local(contexto);points=[a_local(c,m) for c in contexto]
    if not contorno_simple([a_local(c,m) for c in limite]):
        raise ValueError("El contorno de la finca no puede cruzarse consigo mismo")
    xmin,xmax=min(c[0] for c in points),max(c[0] for c in points)
    zmin,zmax=min(c[1] for c in points),max(c[1] for c in points)
    width,depth=xmax-xmin,zmax-zmin
    if min(width,depth)<1 or max(width,depth)>5000:
        raise ValueError("La maqueta admite recortes de 1 a 5000 m por lado. Revisa el contorno")
    padding=max(4,max(width,depth)*.06)
    bounds=[xmin-padding,zmin-padding,xmax+padding,zmax+padding]
    n=resolucion
    coords=[a_geografica(bounds[0]+i/(n-1)*(bounds[2]-bounds[0]),
                         bounds[1]+j/(n-1)*(bounds[3]-bounds[1]),m) for j in range(n) for i in range(n)]
    heights,errors=muestrear(coords,proveedor)
    valid=[v for v in heights if v is not None]
    complete=len(valid)==len(heights)
    datum, fuente, atribucion = FUENTES[proveedor]
    return {"version":1,"marco":m,"limites_m":bounds,"n":n,"cotas_m":heights,
            "limite_entrada":limite,"proveedor":proveedor,
            "datum":datum,
            "estado":"estimado" if complete else "plano_provisional",
            "cota_base_m":min(valid) if valid else None,
            "cota_min_m":min(valid) if valid else None,"cota_max_m":max(valid) if valid else None,
            "paso_m":max(bounds[2]-bounds[0],bounds[3]-bounds[1])/(n-1),
            "puntos_validos":len(valid),"puntos_totales":len(heights),
            "generado_utc":datetime.now(timezone.utc).isoformat(),
            "fuente":fuente,"atribucion":atribucion,
            "advertencias":([] if complete else ["Cotas incompletas: se muestra un plano provisional para diseñar. Las cotas hidráulicas no se sustituyen."])+errors[:3]}


def validar_maqueta(m):
    if not isinstance(m,dict) or m.get("version")!=1:
        raise ValueError("Formato de maqueta no válido")
    n=m.get("n")
    if isinstance(n,bool) or not isinstance(n,int) or n not in (17,33,65):
        raise ValueError("Resolución de maqueta no válida")
    frame=m.get("marco",{})
    if not isinstance(frame,dict):raise ValueError("Referencia de maqueta no válida")
    coord(frame.get("origen"))
    for key in ("x0","y0"):numero(frame.get(key),"Origen del modelo",-30000000,30000000)
    numero(frame.get("escala"),"Escala del modelo",.1,1)
    expected=marco_local([frame["origen"]])
    if any(abs(frame[key]-expected[key])>.001 for key in ("x0","y0","escala")):
        raise ValueError("La referencia del modelo no coincide con su origen geográfico")
    bounds=m.get("limites_m")
    if not isinstance(bounds,list) or len(bounds)!=4:raise ValueError("Recorte de maqueta no válido")
    for value in bounds:numero(value,"Límite del modelo",-10000,10000)
    if not 1<bounds[2]-bounds[0]<=5600 or not 1<bounds[3]-bounds[1]<=5600:
        raise ValueError("Tamaño del recorte no válido")
    heights=m.get("cotas_m")
    if not isinstance(heights,list) or len(heights)!=n*n:raise ValueError("Malla de terreno incompleta")
    numero(m.get("paso_m"),"Paso de la malla",.01,1000)
    for value in heights:
        if value is not None:numero(value,"Cota del modelo",-500,9000)
    original=m.get("limite_entrada")
    if not isinstance(original,list) or not 3<=len(original)<=500:raise ValueError("Contorno del modelo no válido")
    for c in original:coord(c)
    local=[a_local(c,frame) for c in original]
    if not contorno_simple(local) or any(not bounds[0]-.01<=x<=bounds[2]+.01 or not bounds[1]-.01<=z<=bounds[3]+.01 for x,z in local):
        raise ValueError("El contorno guardado queda fuera del recorte o no es válido")
    valid=[v for v in heights if v is not None]
    expected_state="estimado" if len(valid)==n*n else "plano_provisional"
    if m.get("estado")!=expected_state:raise ValueError("El estado de las cotas del modelo es incoherente")
    for key in ("cota_base_m","cota_min_m","cota_max_m"):
        if m.get(key) is not None:numero(m[key],"Referencia vertical del modelo",-500,9000)
    if valid and (m.get("cota_base_m")!=min(valid) or m.get("cota_min_m")!=min(valid) or m.get("cota_max_m")!=max(valid)):
        raise ValueError("Las cotas de referencia no coinciden con la malla")
    if not valid and any(m.get(k) is not None for k in ("cota_base_m","cota_min_m","cota_max_m")):
        raise ValueError("Una malla sin alturas debe conservar las cotas como desconocidas")
    if m.get("proveedor") not in FUENTES:
        raise ValueError("Fuente del modelo no válida")
    if m.get("datum") != FUENTES[m["proveedor"]][0]:
        raise ValueError("La referencia del terreno no coincide con su fuente")
    if m.get("puntos_validos")!=len(valid) or m.get("puntos_totales")!=n*n:
        raise ValueError("El recuento de alturas del modelo es incoherente")
