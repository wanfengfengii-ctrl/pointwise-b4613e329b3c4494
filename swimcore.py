import http.client
import json
import re
import sqlite3
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class Problem(Exception):
    def __init__(self, status, code, details=None):
        super().__init__(code)
        self.status = status
        self.code = code
        self.details = details

    def body(self):
        result = {'error': self.code}
        if self.details is not None:
            result['details'] = self.details
        return result


def fields(value, required=(), optional=()):
    if not isinstance(value, dict):
        raise Problem(400, 'object_required')
    missing = sorted(set(required) - value.keys())
    unexpected = sorted(value.keys() - set(required) - set(optional))
    if missing or unexpected:
        raise Problem(400, 'invalid_fields', {'missing': missing, 'unexpected': unexpected})


def identifier(value, name):
    if not isinstance(value, str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,63}', value):
        raise Problem(400, 'invalid_identifier', name)
    return value


def positive_int(value, name):
    if type(value) is not int or not 1 <= value <= 2**63 - 1:
        raise Problem(400, 'positive_integer_required', name)
    return value


def integer(value, name):
    if type(value) is not int or not -(2**63) <= value <= 2**63 - 1:
        raise Problem(400, 'integer_required', name)
    return value


def text(value, name):
    if not isinstance(value, str) or not 1 <= len(value) <= 256:
        raise Problem(400, 'invalid_text', name)
    return value


def dump(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=True)


@contextmanager
def store(path, *, write=False):
    db = sqlite3.connect(path, timeout=5, isolation_level=None)
    db.row_factory = sqlite3.Row
    try:
        db.execute('PRAGMA foreign_keys = ON')
        db.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
        yield db
        db.commit()
    except BaseException:
        db.rollback()
        raise
    finally:
        db.close()


def initialize(path, *schemas):
    with store(path, write=True) as db:
        for schema in schemas:
            for statement in schema.split(';'):
                if statement.strip():
                    db.execute(statement)


def request_json(peer, operation, payload):
    connection = http.client.HTTPConnection(*peer, timeout=5)
    try:
        connection.request('POST', '/' + operation, dump(payload), {'Content-Type': 'application/json'})
        response = connection.getresponse()
        status = response.status
        value = json.loads(response.read())
        if not isinstance(value, dict):
            raise ValueError('Expected a JSON object')
    except (OSError, http.client.HTTPException, ValueError) as error:
        raise Problem(503, 'peer_unavailable') from error
    finally:
        connection.close()
    if not 200 <= status < 300:
        raise Problem(status, value.get('error', 'peer_error'), value.get('details'))
    return value


class JsonHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        return

    def do_POST(self):
        try:
            size = int(self.headers.get('Content-Length', '0'))
            if not 0 < size <= 1024 * 1024:
                raise Problem(400, 'invalid_body_length')
            value = json.loads(self.rfile.read(size))
            if not isinstance(value, dict):
                raise Problem(400, 'object_required')
        except (ValueError, RecursionError):
            self.send_json(400, {'error': 'invalid_json'})
            return
        except Problem as error:
            self.send_json(error.status, error.body())
            return
        try:
            result = self.dispatch(self.path.removeprefix('/'), value)
        except Problem as error:
            self.send_json(error.status, error.body())
            return
        self.send_json(202 if result.get('state') == 'pending' else 200, result)

    def send_json(self, status, value):
        data = dump(value).encode('utf-8')
        try:
            self.send_response(status)
            self.send_header('Content-Type', 'application/json; charset=utf-8')
            self.send_header('Content-Length', str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError):
            return


class LocalServer(ThreadingHTTPServer):
    def __init__(self, handler, port=0, *, database=None, peer=None):
        super().__init__(('127.0.0.1', port), handler)
        self.database = database
        self.peer = peer
