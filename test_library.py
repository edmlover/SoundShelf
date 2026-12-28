"""Isolated relocation tests. Fixtures contain only inert bytes, no audio decoding."""
from pathlib import Path
import os
import tempfile
import shutil
import sqlite3
from unittest.mock import patch


def rejects(fn):
    try:
        fn()
    except (ValueError, OSError, sqlite3.Error):
        return
    raise AssertionError("Unexpectedly accepted operation")


def test():
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp).resolve()
        os.environ["SOUNDSHELF_DATA"] = str(base/"db")
        import catalog, library, engine
        from analysis_eta import select_pending
        source = base/"木制 & [旧] 100%"
        target = base/"声音 & [新] 100%"
        other = base/"原有库"
        (source/"近景").mkdir(parents=True)
        other.mkdir()
        for name in ["a","b","c","d","e"]:
            (source/"近景"/(name+".wav")).write_bytes(b"fixture")
        (other/"sample.wav").write_bytes(b"sample")
        db = catalog.connect()
        engine.queue.ensure()
        try:
            for folder in (source, other):
                catalog.register(db, folder, catalog.FX, 0)
                catalog.scan(db, str(folder), catalog.FX, 0)
            rows = db.execute("SELECT id,name,path,stamp FROM files WHERE root=? ORDER BY name", (str(source),)).fetchall()
            with db:
                for fid, name, path, stamp in rows:
                    db.execute("""UPDATE files SET state=1,tags='tag',rating=5,fixed='玻璃',custom='手改',
                        guess='旧值',seconds=1,analysis_model='small' WHERE id=?""",(fid,))
                    db.execute("INSERT INTO vectors VALUES(?,?)",(fid,b"keep"))
                    db.execute("INSERT INTO model_vectors VALUES(?,'small',?,?)",(fid,stamp,b"keep2"))
                    db.execute("INSERT INTO analysis_log(fid,path) VALUES(?,?)",(fid,path))
            before = dict(db.execute("SELECT * FROM files WHERE root=?",(str(other),)).fetchone())
            shutil.copytree(source, target)
            changed = target/"近景"/"b.wav"
            changed.write_bytes(b"changed size")
            (target/"近景"/"c.wav").unlink()
            for name in ("d","e"):
                p = target/"近景"/(name+".wav")
                if name=="e":p.write_bytes(b"altered")
                os.utime(p, (1000000000, 1000000000))
            state = dict(basket=[rows[0]["path"],before["path"]],recent=[dict(path=rows[1]["path"])],open=[str(source)])
            args = dict(old=str(source), new=str(target), state=state)
            rejects(lambda:library.relocate(db,dict(args,new=str(other))))
            rejects(lambda:library.relocate(db,dict(args,new=str(source))))
            rejects(lambda:library.relocate(db,args,cancelled=lambda:True))
            blank = base/"空"
            blank.mkdir()
            wrong = library.relocate(db,dict(args,new=str(blank)))
            assert not wrong["canApply"]
            rejects(lambda:library.relocate(db,dict(args,new=str(blank),token=wrong["token"])))
            digest = library.relocate(db,dict(args,verify=True))
            assert digest["verified"]==1 and digest["kept"]==2 and digest["changed"]==2
            args["verify"]=True
            with patch.object(library,"backup",side_effect=OSError("disk full")):
                rejects(lambda:library.relocate(db,dict(args,token=digest["token"])))
            assert not library.pending(db)
            source.rename(base/"离线")
            assert not library.locations(db)[0]["online"]
            rejects(lambda:library.relocate(db,dict(args,token=digest["token"])))
            assert not library.snapshots()
            assert db.execute("SELECT count(*) FROM files WHERE root=?",(str(source),)).fetchone()[0]==5
            check = library.relocate(db,args)
            assert check["kept"]==1 and check["timeOnly"]==2 and check["missing"]==1 and check["recheck"]==3
            with patch.object(library, "transfer", side_effect=[None,ValueError("rollback")]):
                rejects(lambda:library.relocate(db,dict(args,token=check["token"])))
            assert db.execute("SELECT count(*) FROM files WHERE root=?",(str(source),)).fetchone()[0]==5
            moved = library.relocate(db,dict(args,token=check["token"]))
            after = db.execute("SELECT * FROM files WHERE root=? ORDER BY name",(str(target),)).fetchall()
            assert [r["id"] for r in after]==[r["id"] for r in rows]
            assert [r["state"] for r in after]==[1,0,1,0,0] and after[2]["missing"]==1
            assert all((r["fixed"],r["rating"],r["tags"],r["custom"],r["pack"])==("玻璃",5,"tag","手改",target.name) for r in after)
            assert db.execute("SELECT count(*) FROM vectors").fetchone()[0]==2
            assert db.execute("SELECT count(*) FROM model_vectors").fetchone()[0]==2
            assert db.execute("SELECT count(*) FROM analysis_log l JOIN files f ON l.path=f.path").fetchone()[0]==5
            assert before==dict(db.execute("SELECT * FROM files WHERE root=?",(str(other),)).fetchone())
            print("Offline migration, integrity checks, cancellation, pre-change backup and rollback OK")
            transfer = library.pending(db)
            assert transfer["state"]["basket"]==[after[0]["path"],before["path"]]
            assert transfer["state"]["recent"][0]["path"]==after[1]["path"]
            assert transfer["state"]["open"]==[str(target)]
            library.pending(db, transfer["token"])
            assert not library.pending(db)
            shutil.copy2(base/"离线"/"近景"/"c.wav", target/"近景"/"c.wav")
            assert engine.item(after[2]["path"],db)["state"]==1
            catalog.scan(db,str(target),catalog.FX,0)
            result = library.duplicates(db,str(target),lambda *_:None,lambda:False)
            assert result["count"]==1 and result["groups"][0]["count"]==3
            library.restore(db,moved["backup"],transfer["state"])
            assert library.pending(db)["state"]==state
            assert db.execute("SELECT count(*) FROM model_vectors").fetchone()[0]==5
            assert db.execute("SELECT count(*) FROM files WHERE root=?",(str(source),)).fetchone()[0]==5
            assert len(list(select_pending(db,engine.filters,None)))==1
            (base/"离线").rename(source)
            library.pending(db,library.pending(db)["token"])
            verified=library.relocate(db,args)
            library.relocate(db,dict(args,token=verified["token"]))
            assert db.execute("SELECT count(*) FROM model_vectors m JOIN files f ON f.id=m.fid AND f.stamp=m.stamp").fetchone()[0]==3
            library.restore(db,moved["backup"],transfer["state"])
            assert library.fingerprint(db,str(source),lambda *_:None,lambda:False)==dict(done=5,skipped=0)
            assert library.fingerprint(db,str(source),lambda *_:None,lambda:False)["done"]==0
            source.rename(base/"离线")
            plan=library.relocate(db,args)
            assert plan["verified"]==1 and plan["kept"]==3 and plan["changed"]==2
            library.relocate(db,dict(args,token=plan["token"]))
            assert library.overview(db)["roots"][0]["keyed"]==3
            print("Saved fingerprints on disconnected source, changed timestamp vs same-size replacement OK")
            assert db.execute("PRAGMA integrity_check").fetchone()[0]=="ok"
            print("Restore, pending UI replay, history, unchanged timestamps, byte verification and duplicates OK")
        finally:
            db.close()
            engine.queue.shutdown()


if __name__=="__main__":
    test()
