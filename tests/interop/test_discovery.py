import json
from pathlib import Path
import unittest
from googly_23.discovery import Discovery, announcement, name_encode, parse, query, read_name

ROOT=Path(__file__).resolve().parents[2]
class DiscoveryVectors(unittest.TestCase):
    def test_cache_expiry_and_trust_filter(self):
        import asyncio,time
        async def run():
            d=Discovery("a"*64,"127.0.0.1",1)
            class Sock:
                def sendto(self,*args): pass
            d.sock=Sock()
            d.peers["b"*64]=("192.168.1.2",1234,time.monotonic()+30)
            d.peers["c"*64]=("192.168.1.3",1235,time.monotonic()-1)
            self.assertEqual(len(await d.discover(0)),1)
            self.assertEqual(await d.discover(0,{"c"*64}),[])
        asyncio.run(run())

    def test_shared_vectors(self):
        v=json.loads((ROOT/"protocol/test-vectors/discovery.json").read_text())
        self.assertEqual(query().hex(),v["query_hex"])
        peer=v["expected"][0]
        raw=announcement(peer["id"],peer["host"],peer["port"])
        self.assertEqual(raw.hex(),v["response_hex"])
        self.assertEqual([{"id":i,"host":h,"port":p} for i,h,p in parse(raw)],v["expected"])
    def test_dns_pointer_bounds(self):
        with self.assertRaises(ValueError): read_name(b"\xc0\x00",0)
        with self.assertRaises(ValueError): parse(b"\0"*9001)
        with self.assertRaises(ValueError): name_encode("x"*64+".local")
