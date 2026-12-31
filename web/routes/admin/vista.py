"""Pantalla admin: planilla de la cursada elegida."""
from flask import Blueprint, jsonify, render_template, request, session

from web.auth_sesion import (
    admin_required, exige_permiso, redirigir_a_login_sin_sesion, tiene_permiso,
)
from web.constants import PERMISO_EVALUACIONES_GESTIONAR, PERMISO_NOTAS_LEER
from web.cursada_filtro import elegida
from web.notas_vista import ESTADOS as OPCIONES_ESTADO, apellido_corto, valor_celda
from web.routes.admin.panel import _nombre_docente, _token, contexto_admin
from web.services import docentes as servicio_docentes
from web.services import notas as servicio

vista_bp = Blueprint('vista', __name__)

ESTADOS = {
    'cursando': 'Cursando',
    'abandono': 'Abandonó',
    'baja': 'Se dió de baja',
}

CODIGOS_ESTADO = {
    codigo
    for opciones in OPCIONES_ESTADO.values()
    for codigo, _etiqueta in opciones
}


@vista_bp.route('/vista')
@admin_required
def index():
    bloqueo = exige_permiso(PERMISO_NOTAS_LEER)

    if bloqueo:
        return bloqueo

    cursada = elegida(_token())
    resultado = servicio.vista(_token(), cursada['id']) if cursada.get('id') else {'ok': True, 'datos': {}}

    if resultado.get('unauthorized'):
        return redirigir_a_login_sin_sesion()

    datos = resultado.get('datos') or {}
    categorias = datos.get('categorias') or []
    alumnos = datos.get('alumnos') or []
    puede_editar = tiene_permiso(PERMISO_EVALUACIONES_GESTIONAR)

    for alumno in alumnos:
        alumno['estado_etiqueta'] = ESTADOS.get(alumno.get('estado'), alumno.get('estado') or '')
        cursando = alumno.get('estado') == 'cursando'

        for categoria in categorias:
            grupal = categoria.get('modalidad') == 'grupal'
            carga = bool(puede_editar and cursando and categoria.get('requiere_corrector'))

            for instancia in categoria.get('instancias') or []:
                celda = (alumno.get('notas') or {}).get(str(instancia['id']))

                if not celda:
                    continue

                celda['valor'] = valor_celda(categoria.get('criterio'), celda.get('nota'), celda.get('estado'))
                celda['editable'] = bool(
                    carga
                    and instancia.get('estado') == 'abierta'
                    and (not grupal or celda.get('equipo_id'))
                )
                celda['editable_corrector'] = bool(celda['editable'] and not grupal)

    docentes = []
    if puede_editar:
        resultado_docentes = servicio_docentes.listar_docentes(_token())
        docentes = [
            {'id': docente.get('id'), 'apellido': docente.get('apellido') or '',
             'nombre': docente.get('nombre') or '',
             'apellido_corto': apellido_corto(docente.get('apellido') or docente.get('nombre') or '')}
            for docente in (resultado_docentes.get('docentes') or [])
            if docente.get('activo', True)
        ]

    return render_template(
        'admin/vista.html',
        categorias=categorias,
        alumnos=alumnos,
        docentes=docentes,
        opciones=OPCIONES_ESTADO,
        columnas=4 + sum(len(categoria.get('instancias') or []) * 2 for categoria in categorias),
        error=None if resultado.get('ok') else resultado.get('error'),
        **contexto_admin('vista'),
    )


@vista_bp.route('/vista/notas', methods=['POST'])
@admin_required
def guardar_nota():
    """Guarda una celda de la planilla; el corrector queda como el docente logueado."""
    if not tiene_permiso(PERMISO_EVALUACIONES_GESTIONAR):
        return jsonify({'ok': False, 'error': 'Sin permiso para cargar notas.'}), 403

    celda = _entrada_celda(request.get_json(silent=True) or {})

    if celda is None:
        return jsonify({'ok': False, 'error': 'La celda tiene un valor inválido.'}), 400

    resultado = servicio.cargar(_token(), celda['instancia_id'], [celda['entrada']])

    if resultado.get('unauthorized'):
        return jsonify({'ok': False, 'error': 'La sesión venció.'}), 401

    if not resultado.get('ok'):
        return jsonify({'ok': False, 'error': resultado.get('error') or 'No se pudo guardar la nota.'}), 400

    return jsonify({
        'ok': True,
        'valor': celda['entrada'].get('nota') if 'nota' in celda['entrada'] else celda['entrada'].get('estado'),
        'corrector': _apellido_docente(),
    })


def _apellido_docente() -> str:
    """Apellido abreviado del docente logueado, cacheado en sesión."""
    guardado = session.get('apellido_corto')

    if guardado is not None:
        return guardado

    usuario = session.get('usuario') or {}
    docente = servicio_docentes.obtener_docente(_token(), usuario.get('id')).get('datos') or {}
    crudo = docente.get('apellido') or ' '.join((_nombre_docente() or '').split()[1:])
    apellido = apellido_corto(crudo)
    session['apellido_corto'] = apellido

    return apellido


def _entrada_celda(body: dict) -> dict | None:
    """{instancia_id, entrada} para PUT /instancias/{id}/notas; None si es inválida."""
    try:
        instancia_id = int(body.get('instancia_id'))
        estudiante_id = int(body.get('estudiante_id'))
    except (TypeError, ValueError):
        return None

    entrada = {'estudiante_id': estudiante_id}

    if 'corrector_id' in body:
        crudo = body.get('corrector_id')
        try:
            entrada['corrector_id'] = int(crudo) if crudo not in (None, '') else None
        except (TypeError, ValueError):
            return None

        return {'instancia_id': instancia_id, 'entrada': entrada}

    valor = body.get('valor')

    if body.get('criterio') == 'nota':
        try:
            entrada['nota'] = float(str(valor).replace(',', '.'))
        except (TypeError, ValueError):
            return None
    else:
        if valor not in CODIGOS_ESTADO:
            return None

        entrada['estado'] = valor

    return {'instancia_id': instancia_id, 'entrada': entrada}
