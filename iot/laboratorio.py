"""Inicia las tres aplicaciones locales del laboratorio con datos propios del proyecto."""
import base64
import hashlib
import json
import os
import secrets
import shutil
import socket
import subprocess
import sys
import time
from contextlib import ExitStack
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parent.parent
IOT = ROOT / 'iot'
DATA = ROOT / '.laboratorio'
DEPS = ROOT / '.dependencias'
DB_PORT = int(os.getenv('TIC_PUERTO_INFLUX', '18086'))
RED_PORT = int(os.getenv('TIC_PUERTO_EDITOR', '1881'))
GRAFANA_PORT = int(os.getenv('TIC_PUERTO_GRAFANA', '13000'))
RECEPTOR_PORT = int(os.getenv('TIC_PUERTO_RECEPTOR', '1882'))
INFLUX = f'http://127.0.0.1:{DB_PORT}'
EDITOR = f'http://127.0.0.1:{RED_PORT}'
GRAFANA = f'http://127.0.0.1:{GRAFANA_PORT}'
DASHBOARD = GRAFANA + '/d/temperatura-tic/temperatura-del-laboratorio'
ORG = 'laboratorio-tic'
BUCKET = 'temperatura'


def api(url, *, token=None, body=None, basic_password=None):
    headers = {'Accept': 'application/json'}
    if token:
        headers['Authorization'] = 'Token ' + token
    if basic_password is not None:
        pair = ('admin:' + basic_password).encode()
        headers['Authorization'] = 'Basic ' + base64.b64encode(pair).decode()
    data = None
    if body is not None:
        headers['Content-Type'] = 'application/json'
        data = json.dumps(body).encode()
    with urlopen(Request(url, data=data, headers=headers), timeout=3) as response:
        return json.load(response)


def wait_for(url, process, label):
    deadline = time.monotonic() + 100
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError(f'{label} se cerró. Revisa .laboratorio/logs/{label}.log.')
        try:
            with urlopen(url, timeout=2) as response:
                if response.status == 200:
                    return
        except (OSError, URLError):
            pass
        time.sleep(0.5)
    raise RuntimeError(f'{label} aún no responde. Revisa .laboratorio/logs/{label}.log.')


def executable(env_name, name, candidates):
    choices = [os.getenv(env_name), shutil.which(name), *candidates]
    for choice in choices:
        if choice and Path(choice).is_file():
            return Path(choice).resolve()
    raise RuntimeError(f'No se encontró {name}. Indica su ruta en {env_name}.')


def check_ports(contenedores=False):
    puertos = [RED_PORT, DB_PORT, GRAFANA_PORT]
    if contenedores:
        puertos.append(RECEPTOR_PORT)
    for port in puertos:
        with socket.socket() as sock:
            if sock.connect_ex(('127.0.0.1', port)) == 0:
                raise RuntimeError(f'El puerto {port} ya está en uso. Si el laboratorio está abierto, usa su ventana.')


def save_keys(keys, path):
    temp = path.with_suffix('.tmp')
    temp.write_text(json.dumps(keys), encoding='utf-8')
    temp.replace(path)


def configure_database(influx=INFLUX, path=None):
    path = path or DATA / 'credenciales.json'
    path.parent.mkdir(parents=True, exist_ok=True)
    keys = json.loads(path.read_text(encoding='utf-8')) if path.exists() else {}
    if api(influx + '/api/v2/setup')['allowed']:
        keys = {'admin': secrets.token_urlsafe(48), 'password': secrets.token_urlsafe(32)}
        save_keys(keys, path)
        api(influx + '/api/v2/setup', body={'username': 'laboratorio', 'password': keys['password'],
            'org': ORG, 'bucket': BUCKET, 'retentionPeriodSeconds': 0, 'token': keys['admin']})
    if 'admin' not in keys:
        raise RuntimeError('La base ya existe y falta .laboratorio/credenciales.json.')
    if not all(action in keys for action in ('read', 'write')):
        org = api(influx + '/api/v2/orgs?org=' + ORG, token=keys['admin'])['orgs'][0]['id']
        bucket = api(influx + '/api/v2/buckets?name=' + BUCKET, token=keys['admin'])['buckets'][0]['id']
        for action in ('read', 'write'):
            if action not in keys:
                resource = {'type': 'buckets', 'id': bucket, 'orgID': org}
                auth = api(influx + '/api/v2/authorizations', token=keys['admin'], body={
                    'orgID': org, 'description': 'laboratorio-' + action,
                    'permissions': [{'action': action, 'resource': resource}]})
                keys[action] = auth['token']
                save_keys(keys, path)
    return keys


def stop(process):
    if process.poll() is None:
        if os.name == 'nt':
            # Grafana inicia el complemento de InfluxDB como proceso hijo.
            resultado = subprocess.run(['taskkill', '/PID', str(process.pid), '/T', '/F'],
                                       capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)
            if resultado.returncode == 0:
                process.wait(timeout=8)
                return
        process.terminate()
        try:
            process.wait(timeout=8)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()


def start(stack, label, args, **extra_env):
    logs = DATA / 'logs'
    logs.mkdir(parents=True, exist_ok=True)
    log = stack.enter_context((logs / (label + '.log')).open('ab'))
    process = subprocess.Popen([str(arg) for arg in args], cwd=DATA, env={**os.environ, **extra_env},
        stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
        creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    stack.callback(stop, process)
    return process


def iniciar_contenedores(stack):
    sys.path.insert(0, str(ROOT))
    from devops.motor import Docker, Proyecto
    carpeta = DATA / 'devops'
    instalacion = hashlib.sha256(os.path.normcase(str(ROOT)).encode()).hexdigest()[:10]
    proyecto = Proyecto(Docker(ROOT), 'termica-' + instalacion, carpeta / 'recepcion.env')
    imagen = 'infra-termica/receptor:local-' + instalacion
    proyecto.configurar(imagen, DB_PORT, RECEPTOR_PORT)
    proyecto.compose('config', '--quiet')
    proyecto.compose('build', 'receptor')
    stack.callback(proyecto.compose, 'down')
    proyecto.compose('up','-d','--wait','--wait-timeout','120','influxdb')
    keys = configure_database(path=carpeta/'credenciales.json')
    proyecto.configurar(imagen, DB_PORT, RECEPTOR_PORT, keys['write'])
    proyecto.compose('up','-d','--no-build','--wait','--wait-timeout','120','receptor')
    # La URL de los sensores en Windows sigue siendo la misma. La rama HTTP delega en el contenedor.
    flujo = json.loads((IOT/'flujo_temperatura.json').read_text(encoding='utf-8'))
    for nodo in flujo:
        if nodo['id'] == 'publicar_http':
            nodo['url'] = EDITOR + '/api/lecturas'
    entrada = next(n for n in flujo if n['id']=='entrada_http')
    entrada['wires'] = [['recibir_en_docker']]
    flujo.append(dict(id='recibir_en_docker',type='http request',z=entrada['z'],name='Receptor en Docker',
                      method='POST',ret='obj',url=f'http://127.0.0.1:{RECEPTOR_PORT}/api/lecturas',
                      x=450,y=310,wires=[['respuesta_http']]))
    ruta = carpeta/'flujo_windows.json'
    ruta.write_text(json.dumps(flujo,ensure_ascii=False),encoding='utf-8')
    return keys, ruta


def main(al_iniciar=None, *, contenedores=False):
    check_ports(contenedores)
    if not contenedores:
        influx = executable('TIC_INFLUXD', 'influxd.exe', [*DEPS.glob('influx/**/influxd.exe'), 'C:/InfluxData/influxd.exe'])
    grafana = executable('TIC_GRAFANA', 'grafana.exe', [*DEPS.glob('grafana/**/bin/grafana.exe'), *sorted(Path('C:/Grafana').glob('*/bin/grafana.exe'), reverse=True)])
    node = executable('TIC_NODE', 'node.exe', ['C:/Program Files/nodejs/node.exe'])
    red = executable('TIC_NODE_RED_JS', 'red.js', [DEPS / 'node-red/node_modules/node-red/red.js', Path(os.environ['APPDATA']) / 'npm/node_modules/node-red/red.js'])
    db = DATA / 'influxdb'
    db.mkdir(parents=True, exist_ok=True)
    plugins = DATA / 'grafana/plugins'
    plugins.mkdir(parents=True, exist_ok=True)
    datos_tablero = DATA / ('grafana-docker' if contenedores else 'grafana')
    datos_tablero.mkdir(parents=True, exist_ok=True)
    installed_plugin = grafana.parent.parent / 'data/plugins/influxdb'
    if not installed_plugin.is_dir():
        installed_plugin = DEPS / 'plugins/influxdb'
    if installed_plugin.is_dir() and not (plugins / 'influxdb').exists():
        staging = DATA / 'grafana/plugin-influxdb-pendiente'
        shutil.copytree(installed_plugin, staging, dirs_exist_ok=True)
        staging.rename(plugins / 'influxdb')
    provisioning = DATA / 'provisioning'
    for subdir in ('datasources', 'dashboards', 'plugins', 'alerting'):
        (provisioning / subdir).mkdir(parents=True, exist_ok=True)
    fuente = (IOT / 'grafana/provisioning/datasources/influx.yaml').read_text(encoding='utf-8')
    (provisioning / 'datasources/influx.yaml').write_text(fuente.replace('http://127.0.0.1:18086', INFLUX),encoding='utf-8')
    with ExitStack() as stack:
        print('1/3  Abriendo el historial en InfluxDB...', flush=True)
        procesos = []
        marca = DATA / 'historial-docker.activo'
        if contenedores:
            keys, flujo = iniciar_contenedores(stack)
            marca.touch()
            stack.callback(marca.unlink, missing_ok=True)
        else:
            marca.unlink(missing_ok=True)
            storage = start(stack, 'influxdb', [influx, '--http-bind-address', f'127.0.0.1:{DB_PORT}',
                '--bolt-path', db / 'influxd.bolt', '--engine-path', db / 'engine', '--reporting-disabled'])
            wait_for(INFLUX + '/health', storage, 'influxdb')
            keys = configure_database()
            flujo = IOT / 'flujo_temperatura.json'
            procesos.append((storage, 'influxdb'))
        print('2/3  Iniciando el receptor y el simulador de Node-RED...', flush=True)
        receiver = start(stack, 'node-red', [node, red, '--port', str(RED_PORT), '--userDir', DATA / 'node-red',
            '-D', 'uiHost=127.0.0.1', flujo], TIC_INFLUX_ESCRITURA=keys['write'])
        wait_for(EDITOR + '/flows', receiver, 'node-red')
        print('3/3  Preparando el tablero de Grafana...', flush=True)
        board = start(stack, 'grafana', [grafana, 'server', '--homepath', grafana.parent.parent],
            GF_SERVER_HTTP_ADDR='127.0.0.1', GF_SERVER_HTTP_PORT=str(GRAFANA_PORT), GF_SERVER_ROOT_URL=GRAFANA + '/',
            GF_PATHS_DATA=str(datos_tablero), GF_PATHS_LOGS=str(DATA / 'logs'), GF_LOG_MODE='console',
            GF_PATHS_PLUGINS=str(DATA / 'grafana/plugins'), GF_PATHS_PROVISIONING=str(provisioning),
            GF_AUTH_ANONYMOUS_ENABLED='true', GF_AUTH_ANONYMOUS_ORG_ROLE='Viewer',
            GF_SECURITY_ADMIN_PASSWORD=keys['password'], GF_ANALYTICS_REPORTING_ENABLED='false',
            GF_ANALYTICS_CHECK_FOR_UPDATES='false', GF_ANALYTICS_CHECK_FOR_PLUGIN_UPDATES='false',
            GF_PLUGINS_PREINSTALL_DISABLED='true',
            TIC_INFLUX_LECTURA=keys['read'])
        wait_for(GRAFANA + '/api/datasources/uid/influx-laboratorio', board, 'grafana')
        dashboard = json.loads((IOT / 'grafana/dashboards/temperatura.json').read_text(encoding='utf-8'))
        api(GRAFANA + '/api/dashboards/db', basic_password=keys['password'],
            body={'dashboard': dashboard, 'overwrite': True})
        wait_for(GRAFANA + '/api/dashboards/uid/temperatura-tic', board, 'grafana')
        if al_iniciar is not None:
            al_iniciar()
            return
        print(f'Listo.\nSimulador: {EDITOR}\nTablero:   {DASHBOARD}\nCatálogo:  {EDITOR}/catalogo\nDeja abierta esta ventana. Pulsa Enter aquí para detener el laboratorio.', flush=True)
        import msvcrt
        while True:
            if sys.stdin.isatty() and msvcrt.kbhit() and msvcrt.getwch() == '\r':
                return
            for process, label in [*procesos, (receiver, 'node-red'), (board, 'grafana')]:
                if process.poll() is not None:
                    raise RuntimeError(f'{label} se detuvo. Revisa .laboratorio/logs/{label}.log.')
            time.sleep(1)


if __name__ == '__main__':
    try:
        main(contenedores='--contenedores' in sys.argv[1:])
    except KeyboardInterrupt:
        print('Laboratorio detenido.')
    except (OSError, RuntimeError, HTTPError) as exc:
        print('No se pudo iniciar el laboratorio:', exc, file=sys.stderr)
        sys.exit(1)
