"""Check that quick search can run between two main-list pages."""
import os
import tempfile
from pathlib import Path


def run():
    with tempfile.TemporaryDirectory() as folder:
        os.environ["SOUNDSHELF_DATA"] = folder
        import engine
        from catalog import connect
        db = engine.db = connect()
        try:
            db.executemany(
                "INSERT INTO files(id,name,path,cat,mat,tags,rating,missing) VALUES(?,?,?,?,?,?,?,?)",
                [(i, f"hit{i:03}.wav", str(Path(folder)/f"hit{i:03}.wav"),
                  "破碎", "玻璃" if i%2 else "木头", "tEsT", 5 if i==183 else 0, int(i==1))
                 for i in range(1,302)])
            db.commit()
            first = engine.find({"order":"name"})
            assert first["total"] == 300
            assert engine.find_quick("  ") == {"total":0,"rows":[]}
            assert engine.find_quick("no_such_sample")["total"] == 0
            result = engine.find_quick("玻璃 TEST 破碎")
            assert result["total"] == 150 and len(result["rows"]) == 50
            assert result["rows"][0]["id"] == 183
            assert all(r["mat"]=="玻璃" and not r["missing"] for r in result["rows"])
            second = engine.find({"offset":100, "order":"name"})
            assert [r["id"] for r in first["rows"]+second["rows"]] == list(range(2,202))
        finally:
            db.close()
            engine.db = None
    print("Quick search filters, ranking, offline exclusion and page isolation OK")


if __name__ == "__main__":
    run()
