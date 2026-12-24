"""Session storage. Writes succeed only if nobody else changed the session since it was read."""
import json
import time
import zlib

TTL_SECONDS = 7 * 24 * 3600


class Conflict(Exception):
    pass


class MemoryStore:
    def __init__(self, limit: int = 500):
        self.items: dict[str, tuple[int, str]] = {}
        self.limit = limit

    def get(self, sid: str):
        item = self.items.get(sid)
        return (item[0], json.loads(item[1])) if item else None

    def put(self, sid: str, version: int, state: dict) -> None:
        if self.items.get(sid, (0,))[0] != version:
            raise Conflict
        if sid not in self.items and len(self.items) >= self.limit:
            self.items.pop(next(iter(self.items)))
        self.items[sid] = (version + 1, json.dumps(state))


class DynamoStore:
    def __init__(self, table):
        self.table = table

    def get(self, sid: str):
        item = self.table.get_item(Key={"id": sid}, ConsistentRead=True).get("Item")
        if not item or int(item["expires"]) < time.time():
            return None
        return int(item["version"]), json.loads(zlib.decompress(bytes(item["state"])))

    def put(self, sid: str, version: int, state: dict) -> None:
        condition = {
            "ConditionExpression": "attribute_not_exists(id) OR expires < :now",
            "ExpressionAttributeValues": {":now": int(time.time())}} if version == 0 else {
            "ConditionExpression": "version = :v", "ExpressionAttributeValues": {":v": version}}
        try:
            self.table.put_item(Item={"id": sid, "version": version + 1,
                                      "state": zlib.compress(json.dumps(state).encode()),
                                      "expires": int(time.time()) + TTL_SECONDS}, **condition)
        except self.table.meta.client.exceptions.ConditionalCheckFailedException as e:
            raise Conflict from e
