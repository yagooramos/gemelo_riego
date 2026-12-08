"""Cálculo de finca con el motor EPANET 2.2, mediante WNTR."""
import math
from pathlib import Path
import tempfile
import warnings

from finca import validar_proyecto, red_conectada, numero, longitud
from terreno_local import LOCAL
from configuracion import BOMBA_DEFECTO, LIMITES, ZONA_DEFECTO

G = 9.80665
CATALOGO = [
    {"id":"demo_075","nombre":"Bomba A · 0,75 kW (curva de ejemplo)","p2_kw":.75,
     "curva":[[0,48],[3,34],[6,0]],"eta_bomba":.55,"eta_motor":.82,
     "origen":"Curva de ejemplo para estudios. No es un producto comercial."},
    {"id":"demo_150","nombre":"Bomba B · 1,5 kW (curva de ejemplo)","p2_kw":1.5,
     "curva":[[0,68],[4,46],[8,0]],"eta_bomba":.6,"eta_motor":.86,
     "origen":"Curva de ejemplo para estudios. No es un producto comercial."},
    {"id":"demo_220","nombre":"Bomba C · 2,2 kW (curva de ejemplo)","p2_kw":2.2,
     "curva":[[0,90],[5,62],[10,0]],"eta_bomba":.62,"eta_motor":.88,
     "origen":"Curva de ejemplo para estudios. No es un producto comercial."},
]


def validar_bomba(c):
    if not isinstance(c,dict) or not isinstance(c.get("nombre"),str):
        raise ValueError("La curva necesita un nombre")
    numero(c.get("p2_kw"),"Potencia nominal de eje",.01,500)
    numero(c.get("eta_bomba"),"Rendimiento de bomba",.05,1)
    numero(c.get("eta_motor"),"Rendimiento de motor",.05,1)
    curve=c.get("curva",[])
    if not isinstance(curve,list) or not 3<=len(curve)<=30:
        raise ValueError("Importa entre 3 y 30 puntos de curva Q-H")
    last_q,last_h=-1,float("inf")
    for point in curve:
        if not isinstance(point,list) or len(point)!=2:
            raise ValueError("Cada punto de curva debe ser [caudal m³/h, altura m]")
        q,h=numero(point[0],"Caudal de curva",0,10000),numero(point[1],"Altura de curva",0,1000)
        if q<=last_q or h>=last_h:
            raise ValueError("La curva debe crecer en caudal y decrecer en altura")
        last_q,last_h=q,h
    if curve[0][0]!=0:
        raise ValueError("Incluye el punto de cierre (caudal 0) de la curva")
    if not isinstance(c.get("origen"),str) or not c["origen"].strip():
        raise ValueError("Indica la procedencia o documento de la curva")
    return c


def calcular_red(data, bomba_id=BOMBA_DEFECTO, comparar=False):
    p=validar_proyecto(data, hidraulica=True)
    pump,tank,zones=red_conectada(p)
    own=p.get("bomba_personalizada")
    if own is not None:
        validar_bomba(own)
    candidates=CATALOGO+([dict(own,id="personalizada")] if own else [])
    chosen=next((c for c in candidates if c["id"]==bomba_id),None)
    if not chosen:
        raise ValueError("Selecciona una curva de bomba disponible")
    config=p.get("escenario",{})
    power_limit=config.get("potencia_max_kw")
    if power_limit is not None:
        power_limit=numero(power_limit,"Límite de potencia nominal",.01,500)
        candidates=[c for c in candidates if c["p2_kw"]<=power_limit]
        if chosen not in candidates:
            raise ValueError("La bomba seleccionada supera el límite de potencia nominal")
    duration=numero(config.get("minutos",30),"Duración",1,LIMITES['minutos'])
    capacity=numero(config.get("capacidad_m3",10),"Capacidad de depósito",.01,100000)
    initial=numero(config.get("agua_m3",8),"Agua inicial",0,capacity)
    reserve=numero(config.get("reserva_m3",1),"Reserva",0,capacity)
    budget=numero(config.get("presupuesto_m3",10),"Agua máxima por riego",0,100000)
    depth=numero(config.get("altura_deposito_m",2),"Altura útil de depósito",.1,50)
    suction_d=numero(config.get("aspiracion_mm",50),"Diámetro de aspiración",10,1000)
    suction_k=numero(config.get("aspiracion_k",2),"Pérdidas de aspiración",0,10000)
    local = p["sistema_coordenadas"] == LOCAL
    suction_length = longitud([tank["coordenadas"], pump["coordenadas"]], local)
    measured = config.get("aspiracion_longitud_m") if local else None
    settings={"suction_length": measured if measured is not None else max(.05 if local else 1, suction_length),
              "suction_plan": suction_length, "suction_measured": measured is not None, "minutos":duration,"capacidad":capacity,"initial":initial,"reserve":reserve,
              "budget":budget,"depth":depth,"suction_d":suction_d,"suction_k":suction_k}
    if initial<=reserve or budget<=0:
        raise ValueError("No hay agua utilizable por encima de la reserva o el agua máxima del riego es cero")
    results=[]
    for candidate in candidates if comparar else [chosen]:
        try:
            results.append(_ejecutar(p,pump,tank,zones,candidate,settings))
        except Exception as error:
            if not comparar:
                raise
            results.append({"bomba_id":candidate["id"],"bomba_nombre":candidate["nombre"],
                            "estado":"error","cumple":False,"error":str(error)[:300]})
    main=next((r for r in results if r["bomba_id"]==bomba_id),None)
    if main is None or main.get("estado")=="error":
        raise ValueError((main or {}).get("error","Error en la bomba seleccionada"))
    return {"principal":main,"comparacion":results,"geometria":p,
            "origen":"EPANET 2.2 mediante WNTR","limitacion":"Estudio hidráulico. Curvas demo sintéticas o curva aportada; sin validación física, NPSH ni transitorios.",
            "nota":"Presiones y caudales calculados, no lecturas de sensores."}


def _ejecutar(p,pump,tank,zones,candidate,cfg):
    import wntr
    from wntr.network.controls import ControlAction, Control, ValueCondition
    wn=wntr.network.WaterNetworkModel()
    # Todavía no hay tuberías: todos los coeficientes se añaden después en SI.
    with warnings.catch_warnings():
        warnings.filterwarnings("ignore",message="Changing the headloss formula.*")
        wn.options.hydraulic.headloss="D-W"
    wn.options.hydraulic.inpfile_units="LPS"
    wn.options.hydraulic.accuracy=.00001
    wn.options.time.duration=int(cfg["minutos"]*60)
    wn.options.time.hydraulic_timestep=60
    wn.options.time.report_timestep=60
    wn.options.time.rule_timestep=10
    wn.options.quality.parameter="NONE"
    wn.options.hydraulic.emitter_exponent=.5
    area=cfg["capacidad"]/cfg["depth"]
    floor=max(cfg["reserve"],cfg["initial"]-cfg["budget"])
    min_level=floor/area
    initial_level=cfg["initial"]/area
    z=lambda n:n["cota_m"]+n.get("offset_m",0)
    wn.add_tank("DEP",elevation=z(tank),init_level=initial_level,min_level=min_level,
                max_level=cfg["depth"],diameter=math.sqrt(4*area/math.pi))
    wn.add_junction("ASP",elevation=z(pump))
    wn.add_pipe("ASPIRACION","DEP","ASP",length=cfg["suction_length"],
                diameter=cfg["suction_d"]/1000,roughness=.01/1000,minor_loss=cfg["suction_k"])
    for n in p["nodos"]:
        if n["tipo"]!="deposito":
            wn.add_junction(n["id"],elevation=z(n))
    wn.add_curve("CURVA","HEAD",[(q/3600,h) for q,h in candidate["curva"]])
    wn.add_pump("PUMP","ASP",pump["id"],pump_type="HEAD",pump_parameter="CURVA")
    for t in p["tuberias"]:
        wn.add_pipe(t["id"],t["desde"],t["hasta"],length=t["longitud_calculo_m"],
                    diameter=t.get("diametro_mm",32)/1000,roughness=t.get("rugosidad_mm",.01)/1000,
                    minor_loss=t.get("perdidas_k",0))
    for n in zones:
        head=n.get("presion_bar",ZONA_DEFECTO["presion_bar"])*100000/(1000*G)
        wn.get_node(n["id"]).emitter_coefficient=n.get("caudal_m3h",ZONA_DEFECTO["caudal_m3h"])/3600/math.sqrt(head)
    action=ControlAction(wn.get_link("PUMP"),"status",0)
    wn.add_control("RESERVA",Control(ValueCondition(wn.get_node("DEP"),"level","<=",min_level+1e-6),action))
    messages=[]
    with tempfile.TemporaryDirectory(prefix="riego_epanet_") as tmp:
        prefix=str(Path(tmp)/"red")
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            r=wntr.sim.EpanetSimulator(wn).run_sim(file_prefix=prefix,version=2.2,convergence_error=True)
            messages=[str(w.message)[:300] for w in caught]
        inp=Path(prefix+".inp").read_text(encoding="utf-8",errors="replace")
    if getattr(r,"error_code",0) not in (0,None):
        raise ValueError("EPANET no ha convergido; no se admite el resultado")
    times=list(r.node["head"].index)
    flows=r.link["flowrate"]
    pressure=r.node["pressure"]
    status=r.link["status"]
    heads=r.node["head"]
    running=[t for t in times if float(flows.loc[t,"PUMP"])>1e-8 and float(status.loc[t,"PUMP"])>0]
    if not running:
        raise ValueError("La bomba no suministra agua. Revisa su curva, alturas y conexiones")
    q0=float(flows.loc[running[0],"PUMP"])
    h0=float(heads.loc[running[0],pump["id"]]-heads.loc[running[0],"ASP"])
    shaft_peak=0;energy=0;delivered=0;zone_vol={n["id"]:0 for n in zones}
    history=[]
    for index,t in enumerate(times):
        q=max(0,float(flows.loc[t,"PUMP"]))
        h=max(0,float(heads.loc[t,pump["id"]]-heads.loc[t,"ASP"]))
        on=q>1e-8 and float(status.loc[t,"PUMP"])>0
        shaft=1000*G*q*h/candidate["eta_bomba"] if on else 0
        electric=shaft/candidate["eta_motor"]
        shaft_peak=max(shaft_peak,shaft)
        # La presión del tanque es su lámina de agua. Evita la cancelación de
        # precisión float32 al restar una cota absoluta grande del head.
        volume=float(pressure.loc[t,"DEP"])*area
        if index+1<len(times):
            next_t=times[index+1]
            next_volume=float(pressure.loc[next_t,"DEP"])*area
            # EPANET puede cerrar la bomba ENTRE dos instantes de informe.
            # El balance del tanque incluye ese último intervalo parcial;
            # integrar Q(t)*60 s lo sobreestimaría al alcanzar la reserva.
            dv=max(0,volume-next_volume)
            delivered+=dv
            next_on=float(status.loc[next_t,"PUMP"])>0 and float(flows.loc[next_t,"PUMP"])>1e-8
            next_h=max(0,float(heads.loc[next_t,pump["id"]]-heads.loc[next_t,"ASP"]))
            mean_h=(h+next_h)/2 if next_on else h
            energy+=1000*G*mean_h*dv/(candidate["eta_bomba"]*candidate["eta_motor"]*3600000)
            demands={n["id"]:max(0,float(r.node["demand"].loc[t,n["id"]])) for n in zones}
            total_demand=sum(demands.values())
            for ident,demand in demands.items():
                zone_vol[ident]+=dv*demand/total_demand if total_demand else 0
        history.append({"minuto":float(t)/60,"deposito_m3":round(volume,5),"caudal_m3h":round(q*3600,4),
                        "potencia_electrica_kw":round(electric/1000,4),"bomba_activa":on,
                        "zonas":{n["id"]:{"presion_bar":round(float(pressure.loc[t,n["id"]])*1000*G/100000,4),
                                             "caudal_m3h":round(max(0,float(r.node["demand"].loc[t,n["id"]]))*3600,4)} for n in zones}})
    zresult=[]
    for n in zones:
        vals=[float(pressure.loc[t,n["id"]])*1000*G/100000 for t in running]
        qs=[max(0,float(r.node["demand"].loc[t,n["id"]]))*3600 for t in running]
        zresult.append({"id":n["id"],"nombre":str(n.get("nombre",n["id"])),
                        "presion_min_bar":round(min(vals),4),"presion_max_bar":round(max(vals),4),
                        "caudal_inicial_m3h":round(qs[0],4),"volumen_m3":round(zone_vol[n["id"]],5),
                        "requerida_bar":n.get("presion_bar",ZONA_DEFECTO["presion_bar"]),"max_admitida_bar":n.get("presion_max_bar",ZONA_DEFECTO["presion_max_bar"]),
                        "cumple":min(vals)>=n.get("presion_bar",ZONA_DEFECTO["presion_bar"])-.005 and max(vals)<=n.get("presion_max_bar",ZONA_DEFECTO["presion_max_bar"])+.005})
    pipe_result=[]
    for pipe in p["tuberias"]:
        t=running[0]
        loss=float(heads.loc[t,pipe["desde"]]-heads.loc[t,pipe["hasta"]])
        pipe_result.append({"id":pipe["id"],"longitud_m":pipe["longitud_calculo_m"],
                            "caudal_m3h":round(float(flows.loc[t,pipe["id"]])*3600,4),
                            "velocidad_m_s":round(float(r.link["velocity"].loc[t,pipe["id"]]),4),
                            "perdida_m":round(abs(loss),4)})
    notices=[]
    if any(not x["cumple"] for x in zresult):notices.append("Alguna zona queda fuera de su rango de presión")
    if shaft_peak/1000>candidate["p2_kw"]*1.001:notices.append("La potencia de eje calculada supera la nominal declarada del motor")
    if any(float(pressure.loc[t,n["id"]])<-.01 for t in running for n in p["nodos"] if n["tipo"] not in ("deposito",)):
        notices.append("Se calculan presiones negativas en la red; revisar trazado y bombeo")
    if q0*3600>candidate["curva"][-1][0]+.001 or h0<0:
        notices.append("Punto de trabajo fuera de la curva aportada")
    vmin=min(f["deposito_m3"] for f in history)
    tolerance=max(1e-4,cfg["capacidad"]*2e-6)
    if vmin<floor-tolerance:notices.append("No se respeta la reserva o el agua máxima del riego: resultado no aceptable")
    minvolume=min(cfg["initial"]-floor,cfg["budget"])
    if delivered>minvolume+tolerance:notices.append("El volumen calculado excede el agua utilizable: resultado no aceptable")
    stopped=not history[-1]["bomba_activa"]
    hydraulic_ok=not notices
    if stopped:notices.append("La bomba se detiene antes de terminar: se alcanza la reserva o el agua máxima del riego")
    return {"bomba_id":candidate["id"],"bomba_nombre":candidate["nombre"],"origen_curva":candidate["origen"],
            "estado":"calculado","cumple":not notices,"hidraulica_correcta":hydraulic_ok,
            "objetivo_completado":not stopped,"proteccion_agua":stopped,
            "estado_operacion":"parada_protegida" if stopped and hydraulic_ok else "correcto" if not notices else "revisar_red",
            "advertencias":notices,"avisos_motor":messages,
            "motor":"EPANET 2.2","wntr":wntr.__version__,"caudal_inicial_m3h":round(q0*3600,4),
            "altura_bomba_m":round(h0,3),"curva_qh":candidate["curva"],"potencia_eje_max_kw":round(shaft_peak/1000,4),
            "potencia_motor_kw":candidate["p2_kw"],"energia_kwh":round(energy,5),
            "volumen_m3":round(delivered,5),"consumo_especifico_kwh_m3":round(energy/delivered,5) if delivered>0 else None,
            "reserva_m3":cfg["reserve"],
            "aspiracion":{"longitud_m":cfg["suction_length"],"longitud_planta_m":round(cfg["suction_plan"],3),
                          "medida":cfg["suction_measured"]},
            "zonas":zresult,"tuberias":pipe_result,"historial":history,"inp":inp,
            "integracion":"Agua por balance del depósito; reparto por caudales y energía por altura media en intervalos de informe de 60 s.",
            "evaluacion":"Preliminar: presión y potencia de eje. Aspiración/NPSH, transitorios y datos de campo pendientes."}
