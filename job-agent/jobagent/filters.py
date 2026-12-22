"""Prefiltro barato (sin IA): descarta lo obvio y ordena para gastar Claude sólo en lo prometedor."""
from __future__ import annotations

import re

from .models import Job, norm


# Fuentes ya seleccionadas para el perfil (o institucionales): no se descartan por ubicación ni palabras clave
CURATED = ("web:", "alerta:", "vigia:", "pnud", "reliefweb", "manual")

# Lo que Fernando prioriza (08-12-2026): hablar inglés (o francés) todos los días, puestos que exigen maestría
# (menos competencia) e innovación / IA, sobre todo en bancos. Bandera -> bonus en el prefiltro.
SENALES = {
    "ingles_trabajo": (4, re.compile(r"\b(ingles|english)\b[^.]{0,40}\b(avanzado|fluido|fluent|fluency|c1|c2|b2|nativo|native|"
                                     r"proficien\w*|excelente|dominio|required|requerido|indispensable)|"
                                     r"\b(dominio|nivel avanzado|fluidez)[^.]{0,25}\b(ingles|english)\b|\bbilingu\w*")),
    "frances": (3, re.compile(r"\b(frances|french|francais)\b")),
    "pide_maestria": (3, re.compile(r"\b(maestria|magister|master'?s?|mba|postgrado|posgrado)\b")),
    "innovacion_ia": (3, re.compile(r"inteligencia artificial|\bia\b|\bai\b|machine learning|transformacion digital|"
                                    r"analitica avanzada|ciencia de datos|data science|genai")),
}
OTRA_CIUDAD = re.compile(r"santa cruz|cochabamba|sucre|chuquisaca|tarija|oruro|potosi|beni|trinidad|pando|cobija|"
                         r"riberalta|montero|yacuiba|yapacani|tupiza|camiri|guayaramerin|quillacollo|warnes")
OTRA_CIUDAD_OK = re.compile(r"la paz|el alto|remoto|remote|teletrabajo")  # la oferta dice que también es para La Paz
_EN = re.compile(r"\b(the|and|with|you|will|our|for|experience|skills)\b")


def empresas_objetivo(profile: dict) -> list[tuple[str, re.Pattern]]:
    """profile.empresas_objetivo ("Nombre|alias|alias") -> [(nombre, regex que reconoce cualquiera de sus nombres)]."""
    out = []
    for e in profile.get("empresas_objetivo", []) or []:
        nombres = [norm(x.strip()) for x in str(e).split("|") if x.strip()]
        if nombres:
            out.append((str(e).split("|")[0].strip(),
                        re.compile(r"\b(" + "|".join(re.escape(n) for n in nombres) + r")\b")))
    return out


def es_objetivo(company: str, objetivos: list[tuple[str, re.Pattern]]) -> str:
    """Nombre de la empresa objetivo a la que corresponde `company` ('' si ninguna)."""
    c = norm(company)
    return next((n for n, rx in objetivos if c and rx.search(c)), "")


def senales(j: Job) -> list[str]:
    """Banderas de idioma de trabajo, maestría e innovación/IA a partir del título y la descripción."""
    txt = norm(f"{j.title}\n{j.description}")
    out = [k for k, (_, rx) in SENALES.items() if rx.search(txt)]
    if "innovacion_ia" not in out and re.search(r"innovacion|digital|\bdata\b|datos", norm(j.title)):  # en la descripción es relleno
        out.append("innovacion_ia")
    if "ingles_trabajo" not in out and len(_EN.findall(txt[:3000])) >= 25:  # aviso redactado en inglés
        out.append("ingles_trabajo")
    return out


def prefilter(jobs: list[Job], profile: dict) -> list[Job]:
    excl = [norm(x) for x in profile.get("excluir_titulo", [])]
    kws = [norm(k) for k in profile.get("keywords", [])]
    roles = [norm(r) for r in profile.get("roles_objetivo", []) if "completar" not in norm(r)]
    cities = [norm(c) for c in profile.get("ciudades", [])]
    countries = [norm(c) for c in profile.get("paises_region", [])]
    remote_ok = profile.get("acepta_remoto", True)
    max_age = profile.get("agente", {}).get("max_antiguedad_dias", 21)
    objetivos = empresas_objetivo(profile)

    kept = []
    for j in jobs:
        title, desc = norm(j.title), norm(j.description)
        if any(e and e in title for e in excl):
            continue
        age = j.age_days()
        if age is not None and age > max_age and "listado_vigente" not in j.flags:
            continue
        loc = norm(f"{j.location} {j.country}")
        curated = j.source.startswith(CURATED)
        in_place = curated or (
            j.remote and remote_ok
            or any(c in loc for c in cities)
            or j.country.upper() in ("BO",) and not cities
            or any(c in loc for c in countries)
        )
        if not in_place:
            continue
        s = 3.0 if curated else 0.0
        for r in roles:
            if r in title:
                s += 6
            elif all(w in title for w in r.split() if len(w) > 3):
                s += 3
        for k in kws:
            if k in title:
                s += 3
            elif k in desc:
                s += 1
        for f in senales(j):
            if f not in j.flags:
                j.flags.append(f)
            s += SENALES[f][0]
        if es_objetivo(j.company, objetivos):  # empresa objetivo: pasa aunque el cargo no use las palabras clave
            s += 5
            if "empresa_objetivo" not in j.flags:
                j.flags.append("empresa_objetivo")
        if age is not None:
            s += max(0, 2 - age / 7)  # pequeño bonus a lo reciente
        # Bolivia fuera de La Paz/El Alto y presencial: baja en la fila. El 60 % de lo de LinkedIn era Santa Cruz,
        # Cochabamba o provincias y ocupaba cupos de evaluación con puntajes de 10-20 (revisión del 10-12-2026).
        if (not j.remote and OTRA_CIUDAD.search(loc) and not any(c in loc for c in cities)
                and not OTRA_CIUDAD_OK.search(norm(f"{j.title} {desc[:1500]}"))):
            s -= 6
            j.flags.append("otra_ciudad")
        j.prefilter_score = s
        if s > 0 or not kws:
            kept.append(j)
    kept.sort(key=lambda j: j.prefilter_score, reverse=True)
    return kept


def merge_duplicates(jobs: list[Job]) -> list[Job]:
    """La misma oferta publicada en varios portales => una sola, con 'also_on' (y más confianza)."""
    by_fp: dict[str, Job] = {}
    for j in jobs:
        fp = j.fingerprint
        if fp in by_fp and fp.split("|")[0]:
            main = by_fp[fp]
            if j.source not in main.also_on and j.source != main.source:
                main.also_on.append(j.source)
            if len(j.description) > len(main.description):
                main.description = j.description
            main.apply_emails = list(dict.fromkeys(main.apply_emails + j.apply_emails))
        else:  # sin empresa no se puede saber si es la misma oferta: se conserva aparte (antes se pisaba)
            by_fp[fp if fp.split("|")[0] else fp + "|" + j.url] = j
    return list(by_fp.values())


def select_candidates(ranked: list[Job], total: int = 40, max_curated: int = 15) -> list[Job]:
    """Cupos para que ninguna fuente acapare la evaluación: primero lo que trajo la búsqueda web (ya elegido
    para el perfil), luego portales y LinkedIn, y del vigía/PNUD/alertas como máximo la mitad de las plazas
    (o `max_curated`). Si los portales no llenan su parte, el vigía completa el resto."""
    # Solo la búsqueda web de Claude pasa primero. Lo que la PC sube con el mismo formato (vigia_pc, facebook) compite
    # por su puntaje: el 09-12-2026 diez ofertas de CAF coparon la noche y "Jefe Nacional de Planificación
    # Financiera" (Etika, el mejor prefiltro del día) quedó sin evaluar.
    de_pc = lambda j: j.source.startswith(("web:vigia_pc", "web:facebook"))
    web = [j for j in ranked if j.source.startswith("web:") and not de_pc(j)]
    curated_all = [j for j in ranked if (j.source.startswith(CURATED) and not j.source.startswith("web:"))
                   or j.source.startswith("web:vigia_pc")]
    boards = [j for j in ranked if not j.source.startswith(CURATED) or j.source.startswith("web:facebook")]
    out = web[:total]
    cap = min(max_curated, max(1, total // 2))
    curated = curated_all[:cap]
    out += boards[: max(0, total - len(out) - len(curated))]
    out += curated[: max(0, total - len(out))]
    out += curated_all[cap: cap + max(0, total - len(out))]  # rellena si sobran plazas
    return out


# Descarte antes de abrir la página y de gastar una evaluación. Medido el 21-12-2026 sobre lo ya puntuado:
# ninguna de estas reglas habría quitado una oferta de 60 puntos o más.
_AFIN = re.compile(r"financ|presupuest|budget|fp&a|planific|inversi|riesgo|econom|tesorer|treasury|controller|contralor")
_OTRO_OFICIO = re.compile(r"engineer|developer|desarrollador|devops|full.?stack|software|scrum|soporte tecnic|backend|"
                          r"frontend|\bqa\b|co-?founder|\bsales\b|account manager|"
                          r"ejecutiv\w* (comercial|de venta|de negocio)|marketing")
_JUNIOR = re.compile(r"pasant|practicas|\bintern\b|auxiliar|asistente contable")
_SOLO_EMPRESAS = re.compile(r"personas juridicas|empresas? consultora|firmas? (auditora|consultora)|"
                            r"auditoria (financiera )?externa|compra de|invitacion publica")
_MINIMO_6 = ("web:facebook", "trabajito", "computrabajo", "getonbrd", "remotive")


def descarte_por_titulo(title: str) -> str:
    t = norm(title)
    if _OTRO_OFICIO.search(t) and not _AFIN.search(t):
        return "otro_oficio"
    if _JUNIOR.search(t):
        return "junior"
    return "solo_empresas" if _SOLO_EMPRESAS.search(t) else ""


def descarte_previo(j: Job) -> str:
    """Motivo para no evaluar la oferta, o "" si merece evaluación."""
    motivo = descarte_por_titulo(j.title)
    if motivo:
        return motivo
    if "otra_ciudad" in j.flags:
        return "otra_ciudad"
    if j.source.startswith(_MINIMO_6) and j.prefilter_score < 6:
        return "poco_afin"
    for f in j.flags:  # el mismo cargo de la misma organización ya se evaluó y no convenía
        m = re.search(r"^republicada:.*puntaje anterior (\d+)", f)
        if m and int(m.group(1)) < 50:
            return "ya_evaluada"
    return ""


# Requisito de título: en las convocatorias bolivianas la "formación académica" es eliminatoria (cumple / no cumple).
# Si la oferta sólo nombra carreras ajenas (p. ej. "Ingeniería de Sistemas o Informática"), no vale gastar Claude en ella.
TITULO_VENTANA = re.compile(
    r"(formacion academica|formacion profesional|titulo (?:en provision nacional|profesional|universitario|a nivel)|"
    r"licenciatura en|licenciado en|grado academico|profesional (?:titulado |universitario )?en|degree in)(.{0,300})")
TITULO_AJENO = re.compile(
    r"sistemas|informatica|electronica|telecomunicaciones|ingenieria civil|mecanica|electrica|quimica|petrolera|"
    r"minas|geolog|agronom|medicina|enfermeria|bioquimica|farmac|odontolog|derecho|abogad|arquitectura|psicolog|"
    r"comunicacion social|trabajo social|veterinari|ambiental|computer science|software")


def titulo_no_cumple(text: str, propios: list[str]) -> bool:
    """True si la oferta pide títulos y NINGUNO es de la familia de Fernando (economía, finanzas, administración...)."""
    t = norm(text)
    ventanas = [m.group(2) for m in TITULO_VENTANA.finditer(t)]
    if not ventanas:
        return False
    own = [norm(p) for p in propios]
    if any(p in v for v in ventanas for p in own):
        return False
    return any(TITULO_AJENO.search(v) for v in ventanas)
