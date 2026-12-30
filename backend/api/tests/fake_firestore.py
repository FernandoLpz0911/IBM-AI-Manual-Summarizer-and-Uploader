"""The small part of Firestore that the app uses, kept in memory."""
import itertools

from google.cloud.firestore_v1.transforms import Increment


class Snapshot:
    def __init__(self, reference, fields):
        self.id = reference.id
        self.exists = fields is not None
        self._fields = fields

    def to_dict(self):
        return dict(self._fields) if self.exists else None


class Document:
    def __init__(self, db, path):
        self.db, self.path, self.id = db, path, path[-1]

    def collection(self, name):
        return Collection(self.db, (*self.path, name))

    def get(self):
        self.db.reads += 1
        return Snapshot(self, self.db.data.get(self.path))

    def set(self, fields, merge=False):
        old = self.db.data.get(self.path, {}) if merge else {}
        for name, value in fields.items():
            if isinstance(value, Increment):
                value = old.get(name, 0) + value.value
            elif type(value).__name__ == 'Sentinel':  # the server's time
                value = next(self.db.clock)
            old = {**old, name: value}
        self.db.data[self.path] = old

    def update(self, fields):
        assert self.path in self.db.data
        self.set(fields, merge=True)


class Collection:
    def __init__(self, db, path, keep=lambda fields: True, order=None, last=None):
        self.db, self.path, self.keep, self.order, self.last = db, path, keep, order, last

    def document(self, name=None):
        return Document(self.db, (*self.path, name or f'id{next(self.db.ids)}'))

    def where(self, field, operator, value):
        assert operator == '=='
        return Collection(self.db, self.path, lambda fields: fields.get(field) == value)

    def order_by(self, field):
        return Collection(self.db, self.path, order=field)

    def limit_to_last(self, count):
        return Collection(self.db, self.path, order=self.order, last=count)

    def stream(self):
        found = [
            Snapshot(Document(self.db, path), fields) for path, fields in self.db.data.items()
            if path[:-1] == self.path and self.keep(fields)
        ]
        if self.order:
            found.sort(key=lambda snapshot: snapshot.to_dict()[self.order])
        found = found[-self.last:] if self.last else found
        self.db.reads += len(found)
        return found

    get = stream


class Batch:
    def __init__(self):
        self.writes = []

    def set(self, document, fields):
        self.writes.append((document, fields))

    def commit(self):
        assert len(self.writes) <= 500
        for document, fields in self.writes:
            document.set(fields)


class FakeFirestore:
    def __init__(self):
        self.data = {}
        self.reads = 0
        self.ids = itertools.count(1)
        self.clock = itertools.count(1)

    def collection(self, name):
        return Collection(self, (name,))

    def batch(self):
        return Batch()

    def recursive_delete(self, document):
        size = len(document.path)
        self.data = {path: f for path, f in self.data.items() if path[:size] != document.path}
