"""Windows desktop controller. Blender only runs inside the project's job guard."""
import os
import subprocess
import msvcrt
from recipes import root, core, plan, sys, Path

here = Path(__file__).resolve().parent
guard = here.parents[2]/"scripts/guard.py"
blender = Path("C:/Program Files/Blender Foundation/Blender 5.3/blender.exe")
stop = root/"stop"
log = root/"factory.log"


def run(selection, mode, update=print, owns_lock=None):
    with (root/"factory.lock").open("a+b") as lock:
        lock.seek(0)
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            raise RuntimeError("A factory run is already active")
        stop.unlink(missing_ok=True)
        if owns_lock is not None:
            owns_lock.set()
        jobs = plan(selection,mode)
        def valid(job):
            return core.verify(core.destination(root,job),job)
        pending = [job for job in jobs if not valid(job)]
        with log.open("ab") as stream:
            for index,job in enumerate(pending):
                if stop.exists():
                    return "Stopped. Start again to resume."
                update(f"{len(jobs)-len(pending)+index}/{len(jobs)} ready   Ã‚Â·   {job['body']} / {job['id']}")
                core.write_json(root/"pending.json",[job])
                command = ([sys.executable,here/"fabrics.py"] if job["category"]=="materials" else
                           [blender,"-b","-t","2","--factory-startup","--python-exit-code","1","-P",here/"generate.py"])
                result = subprocess.run([sys.executable, guard, "--timeout","1200","--cancel-file",stop,
                    "--",*command],
                    stdout=stream,stderr=subprocess.STDOUT,creationflags=subprocess.CREATE_NO_WINDOW,
                    env=dict(os.environ,BLENDER_USER_RESOURCES=str(root/"profile")))
                if stop.exists():
                    return "Stopped. Start again to resume."
                if result.returncode or not valid(job):
                    raise RuntimeError(f"{job['id']} failed. See {log}")
            from publish import current, signature
            key=signature()
            if key and not current(key) and not stop.exists():
                update("Preparing the game components...")
                result=subprocess.run([sys.executable,guard,"--timeout","300","--cancel-file",stop,
                    "--",sys.executable,here/"compile_people.py"],stdout=stream,stderr=subprocess.STDOUT,
                    creationflags=subprocess.CREATE_NO_WINDOW)
                if stop.exists():
                    return "Stopped. Start again to resume."
                if result.returncode or not current(key):
                    raise RuntimeError(f"Game asset compilation failed. See {log}")
            if key and Path("D:/Downloads/CharacterTextures/manifest.csv").is_file() and not stop.exists():
                update("Verifying local skin and fabric maps...")
                result = subprocess.run([sys.executable, guard, "--timeout", "300", "--cancel-file", stop,
                                         "--", sys.executable, here/"character_maps.py"],
                                        stdout=stream, stderr=subprocess.STDOUT,
                                        creationflags=subprocess.CREATE_NO_WINDOW)
                if stop.exists():
                    return "Stopped. Start again to resume."
                if result.returncode:
                    raise RuntimeError(f"Material import failed. See {log}")
        return f"{len(jobs)}/{len(jobs)} starter jobs verified. {len(pending)} generated."


def window():
    import tkinter as tk
    from tkinter import ttk
    from concurrent.futures import ThreadPoolExecutor
    from queue import SimpleQueue
    from threading import Event
    win=tk.Tk()
    win.title("ASYE   /   Character Factory")
    frame=ttk.Frame(win,padding=24)
    frame.pack()
    sex=tk.StringVar(value="Both")
    status=tk.StringVar(value="Choose a starter library to generate or resume.")
    pool=ThreadPoolExecutor(1)
    messages=SimpleQueue()
    owns_lock=Event()
    task=None

    def tick():
        while not messages.empty():
            status.set(messages.get())
        if not task.done():
            if owns_lock.is_set():
                cancel.configure(state="normal")
            win.after(250,tick)
            return
        try:
            status.set(task.result())
        except Exception as error:
            status.set(str(error))
        for item in controls:
            item.configure(state="normal")
        cancel.configure(state="disabled")

    def start(mode):
        nonlocal task
        for item in controls:
            item.configure(state="disabled")
        owns_lock.clear()
        status.set("Checking existing filesÃ¢â‚¬Â¦")
        task=pool.submit(run,sex.get(),mode,messages.put,owns_lock)
        win.after(250,tick)

    def halt():
        if owns_lock.is_set():
            stop.touch()
        status.set("Stopping BlenderÃ¢â‚¬Â¦")

    def close():
        if task and not task.done():
            halt()
            win.after(500,close)
        else:
            win.destroy()

    ttk.Label(frame,text="Starter library",font=("Segoe UI",16,"bold")).grid(row=0,columnspan=3,sticky="w")
    controls=[]
    for i,name in enumerate(("Male","Female","Both")):
        item=ttk.Radiobutton(frame,text=name,value=name,variable=sex)
        item.grid(row=1,column=i,pady=16)
        controls.append(item)
    for i,mode in enumerate(("Characters","Clothes")):
        item=ttk.Button(frame,text="Start "+mode,command=lambda m=mode:start(m))
        item.grid(row=2,column=i,sticky="ew",padx=3)
        controls.append(item)
    cancel=ttk.Button(frame,text="Stop",command=halt,state="disabled")
    cancel.grid(row=2,column=2,sticky="ew")
    ttk.Label(frame,textvariable=status,width=64,wraplength=440).grid(row=3,columnspan=3,pady=16)
    win.protocol("WM_DELETE_WINDOW",close)
    win.mainloop()


if __name__=="__main__":
    if len(sys.argv)==3:
        print(run(*sys.argv[1:]))
    else:
        window()

