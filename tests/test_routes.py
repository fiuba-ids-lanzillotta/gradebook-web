import requests
import pytest

from app import app as flask_app
from web.routes.admin import docentes as rutas_docentes
from web.services import asistencia as servicio_asistencia
from web.services import cursos as servicio_cursos
from web.services import materias as servicio_materias


@pytest.fixture
def client():
    flask_app.config['TESTING'] = True

    return flask_app.test_client()


# --- zona de estudiante (login_required; services vía requests, mockeado) ---

def _sesion_estudiante(client):
    """Simula un estudiante logueado (la zona del sitio exige sesión)."""
    with client.session_transaction() as sesion:
        sesion['token'] = 'token-estudiante'
        sesion['usuario'] = {'id': 1, 'tipo': 'estudiante', 'email': 'a@fi.uba.ar', 'rol': 'usuario'}


def _sesion_docente_superadmin(client):
    """Simula un docente superadmin logueado (tiene todos los permisos)."""
    with client.session_transaction() as sesion:
        sesion['token'] = 'token-docente'
        sesion['usuario'] = {
            'id': 1,
            'tipo': 'docente',
            'email': 'p@fi.uba.ar',
            'rol': 'super_admin',
            'permisos': [
                'estudiantes.leer',
                'estudiantes.crear',
                'estudiantes.modificar',
                'estudiantes.eliminar',
                'estudiantes.reactivar',
                'docentes.leer',
                'docentes.gestionar',
                'asistencias.leer',
                'asistencias.gestionar',
            ],
        }


def _sesion_docente(client, permisos=()):
    """Simula un docente logueado con permisos puntuales."""
    with client.session_transaction() as sesion:
        sesion['token'] = 'token-docente'
        sesion['nombre_completo'] = 'Profesor Test'
        sesion['usuario'] = {
            'id': 1,
            'tipo': 'docente',
            'email': 'p@fi.uba.ar',
            'rol': 'profesor',
            'permisos': list(permisos),
        }


def test_pagina_inicio_sin_sesion_redirige_a_login(client):
    respuesta = client.get('/')

    assert respuesta.status_code == 302
    assert '/admin/login' in respuesta.headers['Location']


def test_pagina_inicio_ok(client):
    _sesion_estudiante(client)

    respuesta = client.get('/')

    assert respuesta.status_code == 200


def test_pagina_items_ok(client, monkeypatch, respuesta_falsa, cargar_json):
    _sesion_estudiante(client)
    lista = cargar_json('json/items/lista.json')
    monkeypatch.setattr(requests, 'get', lambda *args, **kwargs: respuesta_falsa(200, lista))

    respuesta = client.get('/items')

    assert respuesta.status_code == 200


def test_pagina_items_degrada_si_api_cae(client, monkeypatch):
    _sesion_estudiante(client)

    def _sin_conexion(*args, **kwargs):
        raise requests.exceptions.ConnectionError()

    monkeypatch.setattr(requests, 'get', _sin_conexion)

    respuesta = client.get('/items')

    assert respuesta.status_code == 200


def test_pagina_inexistente_devuelve_404(client):
    respuesta = client.get('/no-existe')

    assert respuesta.status_code == 404


# --- admin (protegido por admin_required) ---

def test_admin_panel_requiere_login(client):
    respuesta = client.get('/admin/')

    assert respuesta.status_code == 302
    assert '/admin/login' in respuesta.headers['Location']


def test_admin_items_requiere_login(client):
    respuesta = client.get('/admin/items')

    assert respuesta.status_code == 302
    assert '/admin/login' in respuesta.headers['Location']


def test_login_exitoso_redirige_al_panel(client, monkeypatch, respuesta_falsa, cargar_json):
    cuerpo = cargar_json('json/auth/login.json')
    monkeypatch.setattr(requests, 'post', lambda *args, **kwargs: respuesta_falsa(200, cuerpo))

    respuesta = client.post('/admin/login', data={'usuario': 'admin', 'password': 'secreto'})

    assert respuesta.status_code == 302
    assert respuesta.headers['Location'].endswith('/admin/')


def test_login_fallido_muestra_pagina(client, monkeypatch, respuesta_falsa):
    monkeypatch.setattr(requests, 'post', lambda *args, **kwargs: respuesta_falsa(401))

    respuesta = client.post('/admin/login', data={'usuario': 'admin', 'password': 'mala'})

    assert respuesta.status_code == 200


# --- recuperación de contraseña (rutas) ---

def test_recuperar_get_ok(client):
    respuesta = client.get('/admin/recuperar')

    assert respuesta.status_code == 200


def test_recuperar_post_muestra_mensaje_uniforme(client, monkeypatch, respuesta_falsa):
    monkeypatch.setattr(requests, 'post', lambda *args, **kwargs: respuesta_falsa(200, {'mensaje': 'ok'}))

    respuesta = client.post('/admin/recuperar', data={'email': 'a@fi.uba.ar'})

    assert respuesta.status_code == 200


def test_cambiar_contrasena_sin_token_muestra_error(client):
    respuesta = client.get('/admin/cambiar-contrasena')

    assert respuesta.status_code == 200
    assert 'enlace' in respuesta.get_data(as_text=True).lower()


def test_cambiar_contrasena_post_ok(client, monkeypatch, respuesta_falsa):
    monkeypatch.setattr(requests, 'post', lambda *args, **kwargs: respuesta_falsa(200, {'mensaje': 'ok'}))

    respuesta = client.post('/admin/cambiar-contrasena',
                            data={'token': 't', 'password': 'nuevaClave1', 'password_confirm': 'nuevaClave1'})

    assert respuesta.status_code == 200


def test_cambiar_contrasena_passwords_no_coinciden(client):
    respuesta = client.post('/admin/cambiar-contrasena',
                            data={'token': 't', 'password': 'a', 'password_confirm': 'b'})

    assert respuesta.status_code == 200
    assert 'coinciden' in respuesta.get_data(as_text=True).lower()


# --- panel: baja / reactivación ---

def test_dar_de_alta_usa_endpoint_reactivacion(client, monkeypatch, respuesta_falsa):
    _sesion_docente_superadmin(client)
    capturado = {}

    def fake_request(method, url, json=None, params=None, headers=None, timeout=None):
        capturado['url'] = url
        return respuesta_falsa(200, {'estado': 'cursando'})

    monkeypatch.setattr(requests, 'request', fake_request)

    respuesta = client.post('/admin/alumnos/7/alta')

    assert respuesta.status_code == 302
    assert '/admin/' in respuesta.headers['Location']
    assert capturado['url'].endswith('/estudiantes/7/reactivacion')


def test_login_estudiante_redirige_al_sitio(client, monkeypatch, respuesta_falsa, cargar_json):
    cuerpo = cargar_json('json/auth/login_estudiante.json')
    monkeypatch.setattr(requests, 'post', lambda *args, **kwargs: respuesta_falsa(200, cuerpo))
    monkeypatch.setattr(requests, 'get', lambda *args, **kwargs: respuesta_falsa(200, cuerpo['usuario']))

    respuesta = client.post('/admin/login', data={'email': 'a@fi.uba.ar', 'password': 'x'})

    assert respuesta.status_code == 302
    assert '/admin/' not in respuesta.headers['Location']


# --- panel: permisos y listado ---

def test_admin_sin_permiso_redirige_a_primera_solapa(client):
    _sesion_docente(client, ['asistencias.leer'])

    respuesta = client.get('/admin/')

    assert respuesta.status_code == 302
    assert respuesta.headers['Location'].endswith('/admin/asistencia')


def test_admin_sin_ningun_permiso_muestra_error(client):
    _sesion_docente(client)

    respuesta = client.get('/admin/')

    assert respuesta.status_code == 200
    assert 'permiso' in respuesta.get_data(as_text=True).lower()


def test_admin_panel_lista_alumnos(client, monkeypatch, respuesta_falsa):
    _sesion_docente(client, ['estudiantes.leer'])

    def fake_request(method, url, params=None, json=None, **kwargs):
        if url.endswith('/cursadas'):
            return respuesta_falsa(200, {'cursadas': [{'id': 1, 'anio': 2026, 'cuatrimestre': 2, 'vigente': True}]})

        return respuesta_falsa(200, {
            'estudiantes': [
                {'id': 1, 'nombre': 'Ana', 'apellido': 'Garcia', 'padron': '123', 'email': 'a@fi.uba.ar', 'estado': 'cursando'},
            ],
            '_links': {},
        })

    monkeypatch.setattr(requests, 'request', fake_request)

    respuesta = client.get('/admin/')

    assert respuesta.status_code == 200
    assert 'Garcia' in respuesta.get_data(as_text=True)


# --- panel: mutaciones de alumnos ---

def test_agregar_alumno_postea_y_redirige_a_busqueda(client, monkeypatch, respuesta_falsa):
    _sesion_docente(client, ['estudiantes.leer', 'estudiantes.crear'])
    capturado = {}

    def fake_request(method, url, json=None, **kwargs):
        capturado['url'] = url
        capturado['json'] = json
        return respuesta_falsa(201, {'id': 9})

    monkeypatch.setattr(requests, 'request', fake_request)

    respuesta = client.post('/admin/alumnos', data={
        'nombre': 'Ana', 'apellido': 'Garcia', 'padron': '123456', 'email': 'a@fi.uba.ar',
    })

    assert respuesta.status_code == 302
    assert 'q=123456' in respuesta.headers['Location']
    assert capturado['url'].endswith('/estudiantes')
    assert capturado['json']['password'] == '123456'


def test_editar_alumno_putea_cambios(client, monkeypatch, respuesta_falsa):
    _sesion_docente(client, ['estudiantes.leer', 'estudiantes.modificar'])
    capturado = {}

    def fake_request(method, url, json=None, **kwargs):
        capturado['url'] = url
        capturado['json'] = json
        return respuesta_falsa(200, {})

    monkeypatch.setattr(requests, 'request', fake_request)

    respuesta = client.post('/admin/alumnos/7/editar', data={
        'nombre': 'Ana', 'apellido': 'Garcia', 'padron': '123', 'email': 'a@fi.uba.ar',
    })

    assert respuesta.status_code == 302
    assert capturado['url'].endswith('/estudiantes/7')
    assert capturado['json']['apellido'] == 'Garcia'


def test_abandonar_postea_estado_abandono(client, monkeypatch, respuesta_falsa):
    _sesion_docente(client, ['estudiantes.leer'])
    capturado = {}

    def fake_request(method, url, json=None, **kwargs):
        capturado['url'] = url
        capturado['json'] = json
        return respuesta_falsa(200, {})

    monkeypatch.setattr(requests, 'request', fake_request)

    respuesta = client.post('/admin/alumnos/7/abandonar')

    assert respuesta.status_code == 302
    assert capturado['url'].endswith('/estudiantes/7/baja')
    assert capturado['json'] == {'estado': 'abandono'}


def test_baja_sin_motivo_no_llama_api(client, monkeypatch, respuesta_falsa):
    _sesion_docente(client, ['estudiantes.leer'])
    llamadas = []

    def fake_post(*args, **kwargs):
        llamadas.append(args)
        return respuesta_falsa(500)

    monkeypatch.setattr(requests, 'post', fake_post)

    respuesta = client.post('/admin/alumnos/7/baja')

    assert respuesta.status_code == 302
    assert llamadas == []


def test_baja_con_motivo_postea_estado(client, monkeypatch, respuesta_falsa):
    _sesion_docente(client, ['estudiantes.leer'])
    capturado = {}

    def fake_request(method, url, json=None, **kwargs):
        capturado['url'] = url
        capturado['json'] = json
        return respuesta_falsa(200, {})

    monkeypatch.setattr(requests, 'request', fake_request)

    respuesta = client.post('/admin/alumnos/7/baja', data={'motivo': 'no rinde'})

    assert respuesta.status_code == 302
    assert capturado['url'].endswith('/estudiantes/7/baja')
    assert capturado['json'] == {'estado': 'baja', 'motivo': 'no rinde'}


def test_descargar_csv_devuelve_archivo(client, monkeypatch, respuesta_falsa):
    _sesion_docente(client, ['estudiantes.leer'])

    def fake_get(url, params=None, **kwargs):
        if url.endswith('/estudiantes/csv'):
            return respuesta_falsa(200, content=b'Legajo;Alumno\n123;Ana\n',
                                   headers={'Content-Type': 'text/csv'})

        return respuesta_falsa(200, {'estudiantes': []})

    monkeypatch.setattr(requests, 'get', fake_get)

    respuesta = client.get('/admin/alumnos/csv')

    assert respuesta.status_code == 200
    assert 'attachment' in respuesta.headers.get('Content-Disposition', '')
    assert 'Legajo' in respuesta.get_data(as_text=True)


def test_subir_csv_sin_archivo_redirige(client):
    _sesion_docente(client, ['estudiantes.crear'])

    respuesta = client.post('/admin/alumnos/csv')

    assert respuesta.status_code == 302
    assert respuesta.headers['Location'].endswith('/admin/')


# --- asistencia (rutas) ---

def test_asistencia_requiere_login(client):
    respuesta = client.get('/admin/asistencia')

    assert respuesta.status_code == 302
    assert '/admin/login' in respuesta.headers['Location']


def test_asistencia_sin_permiso_redirige(client):
    _sesion_docente(client, ['estudiantes.leer'])

    respuesta = client.get('/admin/asistencia')

    assert respuesta.status_code == 302
    assert '/admin/asistencia' not in respuesta.headers['Location']


def test_asistencia_index_ok(client, monkeypatch):
    _sesion_docente(client, ['asistencias.leer'])
    monkeypatch.setattr(servicio_asistencia, 'clase_de_hoy', lambda token: {'ok': True, 'clase': None})

    respuesta = client.get('/admin/asistencia')

    assert respuesta.status_code == 200


def test_crear_clase_sin_permiso_devuelve_403(client):
    _sesion_docente(client, ['asistencias.leer'])

    respuesta = client.post('/admin/asistencia/clases')

    assert respuesta.status_code == 403
    assert respuesta.get_json()['ok'] is False


def test_crear_clase_responde_json(client, monkeypatch):
    _sesion_docente(client, ['asistencias.gestionar'])
    monkeypatch.setattr(servicio_asistencia, 'crear_clase_hoy',
                        lambda token: {'ok': True, 'clase': {'id': 4}, 'clase_id': 4, 'total_estudiantes': 10, 'generados': 10})

    respuesta = client.post('/admin/asistencia/clases')

    assert respuesta.status_code == 200
    assert respuesta.get_json()['ok'] is True
    assert respuesta.get_json()['clase']['id'] == 4


def test_crear_clase_error_api_propaga(client, monkeypatch):
    _sesion_docente(client, ['asistencias.gestionar'])
    monkeypatch.setattr(servicio_asistencia, 'crear_clase_hoy',
                        lambda token: {'ok': False, 'error': 'sin cursada'})

    respuesta = client.post('/admin/asistencia/clases')

    assert respuesta.status_code == 400
    assert respuesta.get_json()['error'] == 'sin cursada'


def test_marcar_asistencia_por_codigo(client, monkeypatch):
    _sesion_docente(client, ['asistencias.gestionar'])
    capturado = {}

    def fake_marcar(token, clase_id, codigo='', padron='', manual=False):
        capturado.update(clase_id=clase_id, codigo=codigo, manual=manual)
        return {'ok': True, 'nombre': 'Ana', 'apellido': 'Garcia', 'padron': '123'}

    monkeypatch.setattr(servicio_asistencia, 'marcar', fake_marcar)

    respuesta = client.post('/admin/asistencia/clases/4/marcar', json={'codigo': 'QR-1'})

    assert respuesta.status_code == 200
    assert capturado == {'clase_id': 4, 'codigo': 'QR-1', 'manual': False}
    assert 'Ana' in respuesta.get_json()['mensaje']


def test_marcar_sin_codigo_ni_padron_400(client):
    _sesion_docente(client, ['asistencias.gestionar'])

    respuesta = client.post('/admin/asistencia/clases/4/marcar', json={})

    assert respuesta.status_code == 400


def test_marcar_con_ambos_codigo_y_padron_400(client):
    _sesion_docente(client, ['asistencias.gestionar'])

    respuesta = client.post('/admin/asistencia/clases/4/marcar',
                            json={'codigo': 'QR-1', 'padron': '123'})

    assert respuesta.status_code == 400


def test_marcar_padron_no_numerico_400(client):
    _sesion_docente(client, ['asistencias.gestionar'])

    respuesta = client.post('/admin/asistencia/clases/4/marcar', json={'padron': 'abc'})

    assert respuesta.status_code == 400


def test_cerrar_clase_redirige_al_listado(client, monkeypatch):
    _sesion_docente(client, ['asistencias.gestionar'])
    monkeypatch.setattr(servicio_asistencia, 'cerrar_clase',
                        lambda token, clase_id: {'ok': True, 'ausentes': 3})

    respuesta = client.post('/admin/asistencia/clases/4/cerrar')

    assert respuesta.status_code == 302
    assert 'clase_id=4' in respuesta.headers['Location']


def test_cerrar_clase_sin_permiso_no_llama_api(client, monkeypatch):
    _sesion_docente(client, ['asistencias.leer'])
    llamadas = []
    monkeypatch.setattr(servicio_asistencia, 'cerrar_clase', lambda *a, **k: llamadas.append(a))

    respuesta = client.post('/admin/asistencia/clases/4/cerrar')

    assert respuesta.status_code == 302
    assert llamadas == []


def test_listado_asistencia_renderiza(client, monkeypatch):
    _sesion_docente(client, ['asistencias.leer'])
    monkeypatch.setattr(servicio_asistencia, 'listar_clases',
                        lambda token, cursada_id=None: {'ok': True, 'clases': [{'id': 4, 'fecha': '2026-09-01', 'titulo': 'Clase 1'}]})
    monkeypatch.setattr(servicio_asistencia, 'listar_asistencias',
                        lambda token, clase_id, **kw: {'ok': True, 'asistencias': [], 'links': {}, 'offset': 0, 'limit': 10})

    respuesta = client.get('/admin/asistencia/listado')

    assert respuesta.status_code == 200


# --- docentes (rutas) ---

def test_docentes_requiere_permiso_lectura(client):
    _sesion_docente(client, ['estudiantes.leer'])

    respuesta = client.get('/admin/docentes')

    assert respuesta.status_code == 302
    assert '/admin/docentes' not in respuesta.headers['Location']


def test_docentes_lista_ok(client, monkeypatch):
    _sesion_docente(client, ['docentes.leer'])
    monkeypatch.setattr(rutas_docentes, 'listar_docentes',
                        lambda token: {'ok': True, 'docentes': [{'id': 1, 'nombre': 'Ana', 'apellido': 'Garcia', 'rol': 'Ayudante', 'email': 'a@fi.uba.ar'}]})
    monkeypatch.setattr(rutas_docentes, 'obtener_catalogo_permisos', lambda token: [])

    respuesta = client.get('/admin/docentes')

    assert respuesta.status_code == 200


def test_crear_docente_campos_incompletos_no_llama_api(client, monkeypatch):
    _sesion_docente(client, ['docentes.gestionar'])
    llamadas = []
    monkeypatch.setattr(rutas_docentes, 'crear_docente', lambda *a, **k: llamadas.append(a))

    respuesta = client.post('/admin/docentes', data={'nombre': 'Ana'})

    assert respuesta.status_code == 302
    assert llamadas == []


def test_crear_docente_ok_asigna_permisos_por_rol(client, monkeypatch):
    _sesion_docente(client, ['docentes.gestionar', 'permisos.asignar'])
    capturado = {}
    catalogo = [{'codigo': 'estudiantes.leer'}, {'codigo': 'docentes.gestionar'}]

    monkeypatch.setattr(rutas_docentes, 'crear_docente',
                        lambda token, nombre, apellido, email, rol: {'ok': True, 'datos': {'id': 5}})
    monkeypatch.setattr(rutas_docentes, 'obtener_catalogo_permisos', lambda token: catalogo)
    monkeypatch.setattr(rutas_docentes, 'actualizar_permisos_docente',
                        lambda token, docente_id, permisos: capturado.update(docente_id=docente_id, permisos=permisos) or True)

    respuesta = client.post('/admin/docentes', data={
        'nombre': 'Ana', 'apellido': 'Garcia', 'email': 'a@fi.uba.ar', 'rol': 'Ayudante',
    })

    assert respuesta.status_code == 302
    assert capturado['docente_id'] == 5
    assert capturado['permisos'] == [
        {'permiso': 'estudiantes.leer', 'concedido': True},
        {'permiso': 'docentes.gestionar', 'concedido': False},
    ]


def test_desactivar_profesor_no_llama_api(client, monkeypatch):
    _sesion_docente(client, ['docentes.gestionar'])
    monkeypatch.setattr(rutas_docentes, 'listar_docentes',
                        lambda token: {'ok': True, 'docentes': [{'id': 7, 'nombre': 'Ana', 'apellido': 'Garcia', 'rol': 'Profesor'}]})
    llamadas = []
    monkeypatch.setattr(rutas_docentes, 'eliminar_docente', lambda *a, **k: llamadas.append(a))

    respuesta = client.post('/admin/docentes/7/desactivar')

    assert respuesta.status_code == 302
    assert llamadas == []


def test_desactivar_ayudante_llama_eliminar(client, monkeypatch):
    _sesion_docente(client, ['docentes.gestionar'])
    capturado = {}
    monkeypatch.setattr(rutas_docentes, 'listar_docentes',
                        lambda token: {'ok': True, 'docentes': [{'id': 7, 'nombre': 'Ana', 'apellido': 'Garcia', 'rol': 'Ayudante'}]})
    monkeypatch.setattr(rutas_docentes, 'eliminar_docente',
                        lambda token, docente_id: capturado.update(docente_id=docente_id) or {'ok': True})

    respuesta = client.post('/admin/docentes/7/desactivar')

    assert respuesta.status_code == 302
    assert capturado['docente_id'] == 7


# --- cursadas (rutas) ---

def test_seleccionar_cursada_guarda_la_elegida(client, monkeypatch):
    _sesion_docente(client, ['cursadas.leer'])
    monkeypatch.setattr('web.routes.admin.panel.opciones', lambda token: [
        {'id': 4, 'anio': 2027, 'cuatrimestre': 1, 'codigo': 'TB022', 'vigente': False},
        {'id': 1, 'anio': 2026, 'cuatrimestre': 2, 'codigo': 'TB022', 'vigente': True},
    ])

    respuesta = client.post('/admin/cursada-activa', data={
        'cursada_id': '4',
        'volver': '/admin/cursadas',
    })

    assert respuesta.status_code == 302
    assert respuesta.headers['Location'].endswith('/admin/cursadas')

    with client.session_transaction() as sesion:
        assert str(sesion['cursada_id']) == '4'


def test_seleccionar_cursada_rechaza_destino_externo(client, monkeypatch):
    _sesion_docente(client, ['cursadas.leer'])
    monkeypatch.setattr('web.routes.admin.panel.opciones', lambda token: [
        {'id': 1, 'anio': 2026, 'cuatrimestre': 2, 'codigo': 'TB022', 'vigente': True},
    ])

    respuesta = client.post('/admin/cursada-activa', data={
        'cursada_id': '1',
        'volver': '//evil.example/robo',
    })

    assert respuesta.status_code == 302
    assert 'evil.example' not in respuesta.headers['Location']


def test_cursadas_requiere_login(client):
    respuesta = client.get('/admin/cursadas')

    assert respuesta.status_code == 302
    assert '/admin/login' in respuesta.headers['Location']


def test_cursadas_sin_permiso_redirige(client):
    _sesion_docente(client, ['estudiantes.leer'])

    respuesta = client.get('/admin/cursadas')

    assert respuesta.status_code == 302
    assert '/admin/cursadas' not in respuesta.headers['Location']


def test_cursadas_index_ok(client, monkeypatch):
    _sesion_docente(client, ['cursadas.leer'])
    monkeypatch.setattr(servicio_cursos, 'listar_cursadas', lambda token: {
        'ok': True,
        'cursadas': [
            {'id': 9, 'codigo': 'TB022', 'nombre': 'IDS', 'anio': 2026, 'cuatrimestre': 2,
             'fecha_inicio': '2026-08-01', 'fecha_fin': '2026-12-15', 'vigente': True},
            {'id': 5, 'codigo': 'TB022', 'nombre': 'IDS', 'anio': 2026, 'cuatrimestre': 1,
             'fecha_inicio': '2026-03-01', 'fecha_fin': '2026-07-15', 'vigente': False},
        ],
    })
    monkeypatch.setattr(servicio_materias, 'listar_materias', lambda token: [
        {'id': 1, 'codigo': 'TB022', 'nombre': 'IDS'},
        {'id': 2, 'codigo': 'TB099', 'nombre': 'Materia sin cursada'},
    ])

    respuesta = client.get('/admin/cursadas')

    assert respuesta.status_code == 200
    html = respuesta.get_data(as_text=True)
    assert 'Cuatrimestre actual' in html
    assert 'class="cursada__codigo"' not in html
    assert '2C 2026' in html
    assert 'data-label="Materia">TB022 · IDS</td>' in html
    assert '(vigente)' not in html
    assert html.count('class="cursada__marca"') == 1
    assert '+ Nueva cursada' not in html
    assert 'id="form-crear-cursada"' not in html
    # El datalist sale del catálogo real, no solo de materias con cursada
    assert 'TB099' in respuesta.get_data(as_text=True)


def test_cursadas_index_vigente_es_la_de_la_catedra(client, monkeypatch):
    # Con dos materias vigentes, la tarjeta muestra la de la cátedra (TB022) y no
    # la primera del orden, aunque TB099 sea más reciente.
    _sesion_docente(client, ['cursadas.leer'])
    monkeypatch.setattr(servicio_cursos, 'listar_cursadas', lambda token: {
        'ok': True,
        'cursadas': [
            {'id': 9, 'codigo': 'TB022', 'nombre': 'IDS', 'anio': 2026, 'cuatrimestre': 2,
             'fecha_inicio': '2026-08-01', 'fecha_fin': '2026-12-15', 'vigente': True},
            {'id': 8, 'codigo': 'TB099', 'nombre': 'Otra', 'anio': 2027, 'cuatrimestre': 1,
             'fecha_inicio': '2027-03-01', 'fecha_fin': '2027-07-15', 'vigente': True},
        ],
    })
    monkeypatch.setattr(servicio_materias, 'listar_materias', lambda token: [])

    respuesta = client.get('/admin/cursadas')

    assert respuesta.status_code == 200
    html = respuesta.get_data(as_text=True)
    assert 'cursada-actual__materia">TB022' in html
    assert 'cursada-actual__periodo">2C 2026' in html
    # La otra vigente sigue en el historial, con su marca de vigente.
    assert 'TB099' in html
    assert html.count('class="cursada__marca"') == 2


def test_cursadas_index_sin_vigente_de_catedra_muestra_vacio(client, monkeypatch):
    # Solo otra materia tiene cursada vigente: la tarjeta queda vacía.
    _sesion_docente(client, ['cursadas.leer'])
    monkeypatch.setattr(servicio_cursos, 'listar_cursadas', lambda token: {
        'ok': True,
        'cursadas': [
            {'id': 8, 'codigo': 'TB099', 'nombre': 'Otra', 'anio': 2027, 'cuatrimestre': 1,
             'fecha_inicio': '2027-03-01', 'fecha_fin': '2027-07-15', 'vigente': True},
        ],
    })
    monkeypatch.setattr(servicio_materias, 'listar_materias', lambda token: [])

    respuesta = client.get('/admin/cursadas')

    assert respuesta.status_code == 200
    assert 'No hay cursada vigente' in respuesta.get_data(as_text=True)


def test_cursadas_index_sin_catalogo_usa_cursadas(client, monkeypatch):
    _sesion_docente(client, ['cursadas.leer'])
    monkeypatch.setattr(servicio_cursos, 'listar_cursadas', lambda token: {
        'ok': True,
        'cursadas': [
            {'id': 9, 'codigo': 'TB022', 'nombre': 'IDS', 'anio': 2026, 'cuatrimestre': 2,
             'fecha_inicio': '2026-08-01', 'fecha_fin': '2026-12-15', 'vigente': True},
        ],
    })
    monkeypatch.setattr(servicio_materias, 'listar_materias', lambda token: [])

    respuesta = client.get('/admin/cursadas')

    assert respuesta.status_code == 200
    assert 'TB022' in respuesta.get_data(as_text=True)


def test_cursadas_index_sin_vigente(client, monkeypatch):
    _sesion_docente(client, ['cursadas.leer', 'cursadas.crear'])
    monkeypatch.setattr(servicio_cursos, 'listar_cursadas', lambda token: {'ok': True, 'cursadas': []})
    monkeypatch.setattr(servicio_materias, 'listar_materias', lambda token: [])

    respuesta = client.get('/admin/cursadas')

    assert respuesta.status_code == 200
    html = respuesta.get_data(as_text=True)
    assert 'No hay cursada vigente' in html
    assert '+ Nueva cursada' in html
    assert 'id="form-crear-cursada"' in html


def test_crear_cursada_postea_a_api(client, monkeypatch, respuesta_falsa):
    _sesion_docente(client, ['cursadas.leer', 'cursadas.crear'])
    capturado = {}

    def fake_request(method, url, json=None, **kwargs):
        capturado['method'] = method
        capturado['url'] = url
        capturado['json'] = json
        return respuesta_falsa(201, {'id': 9})

    monkeypatch.setattr(requests, 'request', fake_request)

    respuesta = client.post('/admin/cursadas', data={
        'codigo': 'tb022', 'nombre': 'IDS', 'anio': '2027', 'cuatrimestre': '1',
        'fecha_inicio': '2027-03-01', 'fecha_fin': '2027-07-15',
    })

    assert respuesta.status_code == 302
    assert capturado['url'].endswith('/cursadas')
    assert capturado['json']['codigo'] == 'TB022'


def test_crear_cursada_fetch_muestra_error_sin_redirigir(client, monkeypatch):
    _sesion_docente(client, ['cursadas.leer', 'cursadas.crear'])
    monkeypatch.setattr(
        servicio_cursos,
        'crear_cursada',
        lambda token, datos: {'ok': False, 'error': 'Cursada duplicada'},
    )

    respuesta = client.post(
        '/admin/cursadas',
        data={'codigo': 'TB022', 'nombre': 'IDS', 'anio': '2027', 'cuatrimestre': '1',
              'fecha_inicio': '2027-03-01', 'fecha_fin': '2027-06-30'},
        headers={'X-Requested-With': 'fetch'},
    )

    assert respuesta.status_code == 400
    assert respuesta.get_json() == {'ok': False, 'error': 'Cursada duplicada'}


def test_crear_cursada_sin_permiso_no_llama_api(client, monkeypatch):
    _sesion_docente(client, ['cursadas.leer'])
    llamadas = []
    monkeypatch.setattr(requests, 'request', lambda *a, **k: llamadas.append(a))

    respuesta = client.post('/admin/cursadas', data={'codigo': 'TB022'})

    assert respuesta.status_code == 302
    assert llamadas == []


def test_editar_cursada_putea_a_api(client, monkeypatch, respuesta_falsa):
    _sesion_docente(client, ['cursadas.leer', 'cursadas.modificar'])
    capturado = {}

    def fake_request(method, url, json=None, **kwargs):
        capturado['method'] = method
        capturado['url'] = url
        return respuesta_falsa(200, {'id': 9})

    monkeypatch.setattr(requests, 'request', fake_request)

    respuesta = client.post('/admin/cursadas/9', data={
        'codigo': 'TB022', 'nombre': 'IDS', 'anio': '2026', 'cuatrimestre': '2',
        'fecha_inicio': '2026-08-01', 'fecha_fin': '2026-12-10',
    })

    assert respuesta.status_code == 302
    assert capturado['method'] == 'PUT'
    assert capturado['url'].endswith('/cursadas/9')


def test_editar_cursada_fetch_muestra_error_sin_redirigir(client, monkeypatch):
    _sesion_docente(client, ['cursadas.leer', 'cursadas.modificar'])
    monkeypatch.setattr(
        servicio_cursos,
        'actualizar_cursada',
        lambda token, cursada_id, datos: {'ok': False, 'error': 'Fechas fuera del cuatrimestre'},
    )

    respuesta = client.post(
        '/admin/cursadas/9',
        data={'codigo': 'TB022', 'nombre': 'IDS', 'cuatrimestre': '2',
              'fecha_inicio': '2027-03-01', 'fecha_fin': '2027-06-30'},
        headers={'X-Requested-With': 'fetch'},
    )

    assert respuesta.status_code == 400
    assert respuesta.get_json()['error'] == 'Fechas fuera del cuatrimestre'


def test_editar_cursada_sin_permiso_no_llama_api(client, monkeypatch):
    _sesion_docente(client, ['cursadas.leer'])
    llamadas = []
    monkeypatch.setattr(requests, 'request', lambda *a, **k: llamadas.append(a))

    respuesta = client.post('/admin/cursadas/9', data={'codigo': 'TB022'})

    assert respuesta.status_code == 302
    assert llamadas == []


def test_equipos_lista_los_de_la_cursada_elegida(client, monkeypatch):
    _sesion_docente(client, ['estudiantes.leer', 'cursadas.leer'])
    filas = [{'id': 1, 'anio': 2026, 'cuatrimestre': 2, 'codigo': 'TB022', 'vigente': True}]
    monkeypatch.setattr('web.cursada_filtro.opciones', lambda token: filas)
    monkeypatch.setattr('web.routes.admin.panel.opciones', lambda token: filas)
    monkeypatch.setattr('web.routes.admin.grupos.servicio.listar', lambda token, cursada_id: {
        'ok': True,
        'datos': {'grupos': [{
            'id': 3, 'nombre': 'Equipo1', 'integrantes': 2, 'tutor_id': None,
            'tutor_nombre': '', 'evaluacion_nombre': 'TP1',
        }]},
    })
    monkeypatch.setattr('web.routes.admin.grupos.listar_docentes', lambda token: {'ok': True, 'docentes': []})

    respuesta = client.get('/admin/equipos')

    assert respuesta.status_code == 200
    html = respuesta.get_data(as_text=True)
    assert 'Equipo1' in html
    assert 'Cerrar grupos' not in html
    assert 'cursada_id' not in html or '1' in html


def test_equipos_muestra_numero_y_cotutor_filtrados_por_cargo(client, monkeypatch):
    _sesion_docente(client, ['estudiantes.leer', 'estudiantes.modificar', 'cursadas.leer'])
    filas = [{'id': 1, 'anio': 2026, 'cuatrimestre': 2, 'codigo': 'TB022', 'vigente': True}]
    monkeypatch.setattr('web.cursada_filtro.opciones', lambda token: filas)
    monkeypatch.setattr('web.routes.admin.panel.opciones', lambda token: filas)
    monkeypatch.setattr('web.routes.admin.grupos.servicio.listar', lambda token, cursada_id: {
        'ok': True,
        'datos': {'grupos': [
            {
                'id': 3, 'numero': 7, 'nombre': 'Equipo1', 'integrantes': 2,
                'tutor_id': 5, 'tutor_nombre': 'Ana Profe', 'cotutor_id': 6,
                'cotutor_nombre': 'Juan Cola', 'evaluacion_nombre': 'TP1',
                'evaluacion_id': 8, 'requiere_corrector': True,
            },
            {
                'id': 4, 'numero': 8, 'nombre': 'Equipo2', 'integrantes': 3,
                'tutor_id': 9, 'tutor_nombre': 'Pablo Ayud', 'cotutor_id': None,
                'cotutor_nombre': '', 'evaluacion_nombre': 'TP1',
                'evaluacion_id': 8, 'requiere_corrector': True,
            },
        ]},
    })
    monkeypatch.setattr('web.routes.admin.grupos.listar_docentes', lambda token: {'ok': True, 'docentes': [
        {'id': 5, 'nombre': 'Ana', 'apellido': 'Profe', 'rol': 'Profesor', 'activo': True},
        {'id': 6, 'nombre': 'Juan', 'apellido': 'Cola', 'rol': 'Colaborador', 'activo': True},
        {'id': 7, 'nombre': 'Luis', 'apellido': 'Ayud', 'rol': 'Ayudante', 'activo': True},
        {'id': 9, 'nombre': 'Pablo', 'apellido': 'Ayud', 'rol': 'Ayudante', 'activo': True},
    ]})

    respuesta = client.get('/admin/equipos')

    assert respuesta.status_code == 200
    html = respuesta.get_data(as_text=True)
    assert '>7<' in html  # numero del equipo
    # tutor: Profesor y Ayudante, no Colaborador
    assert 'name="tutor_3"' in html
    tutor_select = html.split('name="tutor_3"')[1].split('</select>')[0]
    assert 'Ana Profe' in tutor_select and 'Luis Ayud' in tutor_select and 'Juan Cola' not in tutor_select
    # cotutor: Colaborador o Ayudante que no tutoree otro equipo de la evaluación
    cotutor_select = html.split('name="cotutor_3"')[1].split('</select>')[0]
    assert 'Juan Cola' in cotutor_select and 'Luis Ayud' in cotutor_select
    assert 'Ana Profe' not in cotutor_select and 'Pablo Ayud' not in cotutor_select


def test_guardar_tutores_envia_tutor_y_cotutor(client, monkeypatch):
    _sesion_docente(client, ['estudiantes.modificar'])
    llamadas = []
    monkeypatch.setattr('web.routes.admin.grupos.servicio.guardar_tutores', lambda token, asignaciones: (
        llamadas.append(asignaciones) or {'ok': True, 'datos': {'sin_tutor': 0}}))

    respuesta = client.post('/admin/equipos/tutores', data={'tutor_3': '5', 'cotutor_3': '6', 'tutor_4': ''})

    assert respuesta.status_code == 302
    assert llamadas == [[
        {'grupo_id': 3, 'tutor_id': 5, 'cotutor_id': 6},
        {'grupo_id': 4, 'tutor_id': None},
    ]]


# --- perfil del alumno (/perfil) ---

def test_perfil_sin_sesion_redirige_a_login(client):
    respuesta = client.get('/perfil')

    assert respuesta.status_code == 302


def test_perfil_ok_renderiza_categorias(client, monkeypatch, respuesta_falsa):
    _sesion_estudiante(client)
    monkeypatch.setattr(requests, 'request', lambda *args, **kwargs: respuesta_falsa(200, {
        'estudiante': {'id': 1, 'nombre': 'Luz', 'apellido': 'Perez', 'padron': '111111'},
        'categorias': [{
            'nombre': 'Parcial', 'criterio': 'nota', 'modalidad': 'individual',
            'requiere_corrector': True,
            'instancias': [{'id': 10, 'numero': 1, 'nombre': '1er parcial',
                            'nota': 8, 'estado': None, 'corrector': None}],
        }],
    }))

    respuesta = client.get('/perfil')

    assert respuesta.status_code == 200
    html = respuesta.get_data(as_text=True)
    assert 'Luz' in html
    assert 'Parcial' in html
    assert 'Editar' not in html


def test_perfil_error_de_api_no_rompe(client, monkeypatch):
    _sesion_estudiante(client)

    def _cae(*args, **kwargs):
        raise requests.exceptions.ConnectionError('down')

    monkeypatch.setattr(requests, 'request', _cae)

    respuesta = client.get('/perfil')

    assert respuesta.status_code == 200
    assert 'conectar' in respuesta.get_data(as_text=True)


def test_perfil_401_cierra_sesion_y_redirige(client, monkeypatch, respuesta_falsa):
    _sesion_estudiante(client)
    monkeypatch.setattr(requests, 'request', lambda *args, **kwargs: respuesta_falsa(401, {}))

    respuesta = client.get('/perfil')

    assert respuesta.status_code == 302


# --- planilla docente (/admin/vista) ---

def test_vista_sin_sesion_redirige(client):
    respuesta = client.get('/admin/vista')

    assert respuesta.status_code == 302


def test_vista_sin_permiso_redirige(client, monkeypatch):
    _sesion_docente(client, [])
    monkeypatch.setattr('web.routes.admin.panel.opciones', lambda token: [])

    respuesta = client.get('/admin/vista')

    assert respuesta.status_code == 302


def test_vista_ok_renderiza_planilla(client, monkeypatch):
    _sesion_docente(client, ['notas.leer'])
    monkeypatch.setattr('web.routes.admin.vista.elegida', lambda token: {'id': 3})
    monkeypatch.setattr('web.services.notas.vista', lambda token, cursada_id, q='': {
        'ok': True,
        'datos': {
            'categorias': [{
                'id': 1, 'nombre': 'Parcial', 'criterio': 'nota',
                'instancias': [{'id': 10, 'nombre': '1er parcial', 'numero': 1}],
            }],
            'alumnos': [{
                'id': 4, 'apellido': 'Perez', 'nombre': 'Luz', 'padron': '111111',
                'email': 'l@x', 'estado': 'cursando',
                'notas': {'10': {'nota': 8, 'estado': None, 'corrector': 'Gomez'}},
            }],
        },
    })

    respuesta = client.get('/admin/vista')

    assert respuesta.status_code == 200
    html = respuesta.get_data(as_text=True)
    assert 'Perez' in html
    assert 'Parcial' in html
    assert 'Cursando' in html


def test_vista_sin_cursada_elegida_no_rompe(client, monkeypatch):
    _sesion_docente(client, ['notas.leer'])
    monkeypatch.setattr('web.routes.admin.vista.elegida', lambda token: {})

    respuesta = client.get('/admin/vista')

    assert respuesta.status_code == 200


def test_vista_marca_celdas_editables(client, monkeypatch):
    """Solo se puede editar: con permiso, alumno cursando, categoría con
    corrector, instancia abierta y (en grupal) el alumno con equipo."""
    _sesion_docente(client, ['notas.leer', 'evaluaciones.gestionar'])
    monkeypatch.setattr('web.routes.admin.vista.elegida', lambda token: {'id': 3})
    monkeypatch.setattr('web.services.notas.vista', lambda token, cursada_id, q='': {
        'ok': True,
        'datos': {
            'categorias': [
                {'id': 1, 'nombre': 'Parcial', 'criterio': 'nota',
                 'modalidad': 'individual', 'requiere_corrector': True,
                 'instancias': [{'id': 10, 'nombre': '1er parcial', 'numero': 1, 'estado': 'abierta'}]},
                {'id': 2, 'nombre': 'TP', 'criterio': 'nota',
                 'modalidad': 'grupal', 'requiere_corrector': True,
                 'instancias': [{'id': 20, 'nombre': 'Entrega', 'numero': 1, 'estado': 'cerrada'}]},
            ],
            'alumnos': [
                {'id': 4, 'apellido': 'Perez', 'nombre': 'Luz', 'padron': '1', 'email': 'l@x',
                 'estado': 'cursando',
                 'notas': {'10': {'nota': 8, 'estado': None, 'corrector': 'G'},
                           '20': {'nota': None, 'estado': None, 'corrector': '', 'equipo_id': 9}}},
                {'id': 5, 'apellido': 'Sosa', 'nombre': 'Ana', 'padron': '2', 'email': 'a@x',
                 'estado': 'abandono',
                 'notas': {'10': {'nota': 5, 'estado': None, 'corrector': ''},
                           '20': {'nota': None, 'estado': None, 'corrector': '', 'equipo_id': None}}},
            ],
        },
    })

    respuesta = client.get('/admin/vista')

    assert respuesta.status_code == 200
    html = respuesta.get_data(as_text=True)
    # Luz (cursando): la instancia abierta es editable; la cerrada no.
    assert 'data-instancia="10"' in html
    assert 'data-instancia="20"' not in html
    # Ana (abandono): ninguna celda editable.
    assert 'data-estudiante="5"' not in html


def test_vista_post_nota_200(client, monkeypatch):
    capturado = {}
    _sesion_docente(client, ['evaluaciones.gestionar'])

    def _cargar(token, instancia_id, notas):
        capturado['instancia'] = instancia_id
        capturado['notas'] = notas

        return {'ok': True, 'datos': {}}

    monkeypatch.setattr('web.services.notas.cargar', _cargar)
    monkeypatch.setattr(
        'web.services.docentes.obtener_docente',
        lambda token, docente_id: {'ok': True, 'datos': {'apellido': 'Test'}})

    respuesta = client.post('/admin/vista/notas', json={
        'instancia_id': 10, 'estudiante_id': 4, 'criterio': 'nota', 'valor': '7.5',
    })

    assert respuesta.status_code == 200
    assert respuesta.get_json()['ok'] is True
    assert respuesta.get_json()['corrector'] == 'Test'
    assert capturado['notas'] == [{'estudiante_id': 4, 'nota': 7.5}]


def test_vista_post_nota_sin_permiso_403(client):
    _sesion_docente(client, ['notas.leer'])

    respuesta = client.post('/admin/vista/notas', json={
        'instancia_id': 10, 'estudiante_id': 4, 'criterio': 'nota', 'valor': '7.5',
    })

    assert respuesta.status_code == 403


def test_vista_post_corrector_200(client, monkeypatch):
    """Solo-corrector: pasa corrector_id (o null para desasignar) a la API."""
    capturado = {}
    _sesion_docente(client, ['evaluaciones.gestionar'])

    def _cargar(token, instancia_id, notas):
        capturado['notas'] = notas

        return {'ok': True, 'datos': {}}

    monkeypatch.setattr('web.services.notas.cargar', _cargar)
    monkeypatch.setattr(
        'web.services.docentes.obtener_docente',
        lambda token, docente_id: {'ok': True, 'datos': {'apellido': 'Test'}})

    respuesta = client.post('/admin/vista/notas', json={
        'instancia_id': 10, 'estudiante_id': 4, 'corrector_id': 9,
    })

    assert respuesta.status_code == 200
    assert capturado['notas'] == [{'estudiante_id': 4, 'corrector_id': 9}]

    respuesta = client.post('/admin/vista/notas', json={
        'instancia_id': 10, 'estudiante_id': 4, 'corrector_id': '',
    })

    assert respuesta.status_code == 200
    assert capturado['notas'] == [{'estudiante_id': 4, 'corrector_id': None}]


def test_vista_post_estado_invalido_400(client, monkeypatch):
    _sesion_docente(client, ['evaluaciones.gestionar'])

    respuesta = client.post('/admin/vista/notas', json={
        'instancia_id': 10, 'estudiante_id': 4,
        'criterio': 'aprobado_desaprobado', 'valor': 'regular',
    })

    assert respuesta.status_code == 400
    assert respuesta.get_json()['ok'] is False


# --- perfil del alumno abierto desde un equipo ---

def test_perfil_desde_equipo_vuelve_al_equipo(client, monkeypatch):
    _sesion_docente(client, ['notas.leer'])
    monkeypatch.setattr('web.routes.admin.panel.elegida', lambda token: {'id': 3})
    monkeypatch.setattr('web.services.notas.calificaciones',
                        lambda token, cursada_id, estudiante_id: {
                            'ok': True,
                            'datos': {'estudiante': {'id': 4, 'nombre': 'Luz', 'apellido': 'Perez'},
                                      'categorias': []},
                        })

    respuesta = client.get('/admin/alumnos/4?equipo=9')

    assert respuesta.status_code == 200
    html = respuesta.get_data(as_text=True)
    assert '/equipos/9' in html
    assert 'name="equipo" value="9"' in html


def test_perfil_sin_equipo_vuelve_al_listado(client, monkeypatch):
    _sesion_docente(client, ['notas.leer'])
    monkeypatch.setattr('web.routes.admin.panel.elegida', lambda token: {'id': 3})
    monkeypatch.setattr('web.services.notas.calificaciones',
                        lambda token, cursada_id, estudiante_id: {
                            'ok': True,
                            'datos': {'estudiante': {'id': 4}, 'categorias': []},
                        })

    respuesta = client.get('/admin/alumnos/4')

    assert respuesta.status_code == 200
    assert 'name="equipo"' not in respuesta.get_data(as_text=True)
