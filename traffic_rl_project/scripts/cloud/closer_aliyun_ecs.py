"""本地收账 closer（机制级防空转，2026-11-17 三次空转事故后立项）。

设计目标：**不管**云端任务成败、**不管** WorkBuddy 会话是否存活，实例到点必停费。
以 Windows 计划任务（schtasks）注册运行，独立于聊天会话进程树。

触发停机条件（任一满足即触发，不依赖人对"成败"的判读）：
  1. done marker 文件出现在云上（任务正常收尾标记）
  2. exit-pattern 在本次运行的**独立日志**中出现（脚本自记的退出码行）
  3. **失败/破线标记出现（--abort-glob，如 BREAK_LINE.txt / DEAD_*.txt）**——
     2026-11-18 nincr ep10 实弹暴露：快评破线后训练还活着，而 closer 只认正常退出
     与 deadline，失败标记出现时它一直空等=实例继续计费。失败标记 = 立即收账。
  4. 硬 deadline 到（--deadline-min；**检测无关**，这是最后一道，永不缺席）

⚠️ 不可达触发器已废除（2026-11-18 00:24 误杀事故）："ssh 连续 3 次不可达 → 疑似已
poweroff → 补 API stop"把 **ssh 超时 ≠ 机器关机** 两件事划了等号——三次 rc=124 网络
抖动就把健康运行的实例停了。不可达只计数、只留痕，**永不触发停机**；机器真挂了 billing
由 deadline 兜底，误杀概率归零优先于早停几分钟。

误杀防线（19:12 事故教训：closer grep 共享日志匹配到历史崩溃行，误杀健康评估）：
  - 只读 --log 指定的**本次运行独立日志**，禁止任何形式的共享日志/历史日志匹配；
  - exit-pattern 匹配到的行必须带本次运行的启动标记之后的时间戳才有效（--start-marker 校验）。

用法（通常经 schtasks 注册，勿在 IDE 终端长跑——EXECUTION_RULES §长跑）：
  D:/Anaconda/python.exe scripts/cloud/closer_aliyun_ecs.py \
    --instance i-xxxx --deadline-min 120 \
    --ip 47.120.11.1 \
    --marker /root/proj/outputs/logs/cloud/RUN.DONE \
    --log /root/proj/outputs/logs/cloud/run.log \
    --start-marker RERUN_START --exit-pattern "EXIT_EVAL_EP|EXIT_TRAIN" \
    --pull-glob "/root/proj/outputs/results/**/*pilot*" \
    --pull-dir outputs/results/decompose

停机动作 = instance_state_aliyun_ecs 的 stop 逻辑（StopCharging + 回执复核），产物先 pull 后停。
AK：~/.aliyun_ak.txt（只读，不复制、不落日志）。
"""
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
from datetime import datetime, timedelta

from ak_path import resolve_ak_file

KEY = os.path.expanduser("~/.ssh/cloud_traffic")
DEFAULT_REGION = "cn-heyuan"
SELF_LOG = ""
# 空 ssh 配置：-F 指向真实空文件以绕过用户 config（"NUL" 只有 Windows-OpenSSH 认，Git-ssh 不认）
_EMPTY_CFG = os.path.join(os.path.dirname(os.path.abspath(__file__)), "_empty_ssh_config")


def log(msg):
    line = f"[closer {datetime.now().strftime('%F %T')}] {msg}"
    print(line, flush=True)
    if SELF_LOG:
        with open(SELF_LOG, "a", encoding="utf-8") as f:
            f.write(line + "\n")


def _ssh_exe():
    """计划任务环境 PATH 不全/不可靠：显式解析 ssh.exe（19:19 心跳 rc=124 教训）。"""
    cand = [
        shutil.which("ssh"),
        r"C:\Windows\System32\OpenSSH\ssh.exe",
        r"C:\Program Files\Git\usr\bin\ssh.exe",
    ]
    for c in cand:
        if c and os.path.exists(c):
            return c
    raise FileNotFoundError("找不到 ssh.exe")


def ssh(ip, cmd, timeout=25):
    """返回 (rc, stdout)。rc!=0 视为不可达证据。

    -F NUL  绕过用户 ssh config（计划任务环境下 config 内容可能引发挂起）
    BatchMode=yes  禁一切交互提示，宁可快速失败也不挂起
    失败时 stderr 首行落自志（rc=255/124 排障需要，2026-11-18 w4cover 全程不可达教训）
    """
    argv = [_ssh_exe(), "-i", KEY, "-F", _EMPTY_CFG, "-o", "BatchMode=yes",
            "-o", "ConnectTimeout=10", "-o", "StrictHostKeyChecking=accept-new",
            f"root@{ip}", cmd]
    try:
        # Scheduled-task hidden consoles have an inherited/invalid stdin handle;
        # Windows OpenSSH can authenticate then hang indefinitely unless stdin is
        # explicitly DEVNULL (2026-12-16 measured: 3/3 inherit timeouts vs 3/3 ok).
        p = subprocess.run(argv, capture_output=True, text=True, timeout=timeout,
                           stdin=subprocess.DEVNULL)
        if p.returncode != 0 and SELF_LOG:
            err1 = (p.stderr or "").strip().splitlines()[:1]
            log(f"ssh 失败 rc={p.returncode} cmd[:60]={cmd[:60]!r} stderr={err1}")
        return p.returncode, p.stdout
    except subprocess.TimeoutExpired as e:
        if SELF_LOG:
            err1 = ((e.stderr or b"").decode("utf-8", "ignore").strip().splitlines()[:1])
            log(f"ssh 超时({timeout}s) cmd[:60]={cmd[:60]!r} stderr={err1}")
        # 网络抖动（丢包→SYN 重传）下单次超时不代表链路坏：隔 5s 重试一次
        time.sleep(5)
        try:
            p = subprocess.run(argv, capture_output=True, text=True, timeout=timeout,
                               stdin=subprocess.DEVNULL)
            if p.returncode != 0 and SELF_LOG:
                err1 = (p.stderr or "").strip().splitlines()[:1]
                log(f"ssh 重试失败 rc={p.returncode} stderr={err1}")
            return p.returncode, p.stdout
        except subprocess.TimeoutExpired:
            return 124, ""


def trigger_met(args):
    """返回 (是否触发, 原因)。

    退出码行语义（19:26 提前停机教训）：多阶段任务逐段写 EXIT_* 行，
    第一条 EXIT 行 ≠ 任务完成——必须凑满 --exit-min-count 条才算全部收尾。
    不可达（unreachable）永不触发停机（00:24 误杀事故）。

    【2026-11-18 失败标记】每条探测输出加 ABORT:/DONE:/EXIT: 前缀再解析：
    避免"basename 子串恰好出现在无关行"造成误判（19:12 误杀同类风险）。
    """
    parts = []
    for pat in args.abort_glob:
        parts.append(f"for f in {pat}; do [ -e \"$f\" ] && echo \"ABORT:$f\"; done")
    parts.append(f"ls {args.marker} 2>/dev/null | sed 's/^/DONE:/'")
    parts.append(
        f"awk '/{args.start_marker}/{{found=1}} found' {args.log} 2>/dev/null "
        f"| grep -E '{args.exit_pattern}' | tail -{args.exit_min_count} "
        f"| sed 's/^/EXIT:/'")
    rc, out = ssh(args.ip, "; ".join(parts), timeout=60)
    if rc != 0:
        return False, ""
    lines = [ln.strip() for ln in out.strip().splitlines() if ln.strip()]
    for ln in lines:
        if ln.startswith("ABORT:"):
            return True, f"失败/破线标记出现：{ln[len('ABORT:'):]}"
    if any(ln.startswith("DONE:") for ln in lines):
        return True, "done marker 出现"
    exits = [ln[len('EXIT:'):] for ln in lines if ln.startswith("EXIT:")]
    if len(exits) >= args.exit_min_count:
        return True, f"独立日志退出码行凑满 {args.exit_min_count} 条：{exits}"
    return False, ""


def quick_eval_pending(args) -> str:
    """返回"快评尚未完成"的说明；已完成则返回空串。

    ⚠️ 【2026-11-21 §19.73 缺陷修复】实测事故：第 12 投干预侧训练 21:28:37 正常结束
    ⇒ bootstrap 写 `exit_code.txt` ⇒ closer 判据命中（marker 出现）⇒ **21:31:43 立刻
    回传 + 停机** ⇒ 而 ep4 的整程快评（需 20–24 min）**还没开始** ⇒ 该集读数**永久丢失**。

    根因：closer 的完成判据只有"marker 出现 / 退出码行凑满"，**都与快评是否跑完无关**。
    ⇒ 修法：停机前核对"**应评估的集号是否都已评估完**"：
        应评估集号 = {EVERY, 2·EVERY, …} ∩ [1, 最终集数]
      其中 EVERY 从快评看护日志的 `watch_start … every=N` 读，
      最终集数从训练历史 CSV 的最后一行 episode 读，
      已评估集号从 `.quick_eval_done` 读。
      **未全部覆盖 ⇒ 继续轮询等待**（日志说明在等哪一集）。

    ⚠️ 为什么不能只看"标记文件非空"：第 12 投事故里 `.quick_eval_done` 里**已有 ep2**，
    若只判非空 ⇒ ep4 未评估也会被当成"已完成"⇒ **同样丢读数**（必须逐集核对）。

    ⚠️ **不引入无限等待**：等待有硬 deadline 兜底（`--deadline-min`），
    且破线标记（`--abort-glob`）仍然**立即**停机（破线时不需要等快评）。
    """
    if not args.quick_eval_dir:
        return ""
    cmd = (
        "every=$(grep -oE 'every=[0-9]+' " + args.quick_eval_log
        + " 2>/dev/null | tail -1 | cut -d= -f2); "
        "last=$(tail -1 " + args.quick_eval_dir
        + "/train_history_*_seed0.csv 2>/dev/null | cut -d, -f1); "
        # 【2026-11-22 §19.80 修复】看护 `cover_quick_eval_watch.sh` 用 `echo $ep >>`
        # 写 .quick_eval_done ⇒ **每行一个集号**（"2\n4\n"）。原写法 `tr -d '\n'`
        # 把换行删掉 ⇒ "24" ⇒ closer 解析成 ['24']，与应评估集 [2,4] 永不匹配
        # ⇒ 破线后 closer 无限等待、实例空转计费（第13投实弹暴露，手动停机止损）。
        # 正确：把换行**转成逗号**（"2,4,"），保留集边界。
        "done_list=$(cat " + args.quick_eval_dir
        + "/.quick_eval_done 2>/dev/null | tr '\n' ','); "
        "echo EVERY=$every; echo LAST=$last; echo DONE=$done_list"
    )
    rc, out = ssh(args.ip, cmd, timeout=40)
    if rc != 0:
        return ""          # ssh 不可达 ⇒ 交给主循环的 unreachable 逻辑，不误判
    kv = {}
    for ln in (out or "").splitlines():
        ln = ln.strip()
        if "=" in ln:
            k, _, v = ln.partition("=")
            kv[k.strip()] = v.strip()
    every_s = kv.get("EVERY", "")
    last_s = kv.get("LAST", "")
    done_s = kv.get("DONE", "")
    if not every_s or not last_s:
        # 读不到（训练还没开始 / 看护还没启动 / 训练历史还没落盘）⇒ 不阻塞
        # （此刻训练本身还没结束，closer 本来也不会触发；避免误卡）
        return ""
    try:
        every = int(every_s)
        last = int(last_s)
    except ValueError:
        return ""
    if every <= 0 or last <= 0:
        return ""
    done = {x.strip() for x in done_s.split(",") if x.strip()}
    expected = [e for e in range(every, last + 1, every)]
    missing = [e for e in expected if str(e) not in done]
    if missing:
        return (f"快评尚未完成：应评估集 {expected}（EVERY={every}、最终集={last}），"
                f"已完成 {sorted(done)}，**缺 {missing}**"
                f"⇒ 继续等待（防止训练一结束就杀掉正在跑的整程快评，§19.73）")
    return ""


def _verify_pulled_sha256(pull_dir):
    """If a .sha256 manifest was pulled beside its archive, verify before stopping."""
    names = [n for n in os.listdir(pull_dir) if n.endswith(".sha256")]
    for sha_name in names:
        target = os.path.join(pull_dir, sha_name[:-7])
        if not os.path.isfile(target):
            log(f"⚠️ 回传校验失败：缺 {target}")
            return False
        try:
            expected = open(os.path.join(pull_dir, sha_name), encoding="utf-8").read().split()[0].lower()
            h = hashlib.sha256()
            with open(target, "rb") as f:
                for chunk in iter(lambda: f.read(4 * 1024 * 1024), b""):
                    h.update(chunk)
            actual = h.hexdigest()
        except Exception as exc:
            log(f"⚠️ 回传校验异常：{sha_name} {exc!r}")
            return False
        if actual != expected:
            log(f"⚠️ 回传 SHA256 不匹配：{target} local={actual} expected={expected}")
            return False
        log(f"回传校验通过 SHA256 {target} {actual[:16]}...")
    return True


def _remote_glob_matches(ip, pattern, timeout=20):
    """Return True/False if remote glob has matches; None if ssh itself failed."""
    matches, out = ssh(
        ip, "for f in " + pattern + '; do [ -e "$f" ] && printf "MATCH:%s\\n" "$f"; done',
        timeout=timeout)
    if matches != 0:
        return None
    return any(line.startswith("MATCH:") for line in out.splitlines())


def _pull_remote_only(args):
    globs = list(args.pull_glob or [])
    if not globs or not args.pull_dir:
        return True
    os.makedirs(args.pull_dir, exist_ok=True)
    ssh_path = _ssh_exe()
    scp = os.path.join(os.path.dirname(ssh_path), "scp.exe")
    if not os.path.exists(scp):
        log(f"⚠️ 找不到 scp（{scp}），跳过产物回传")
        return False
    # 【2026-11-19】支持多个 --pull-glob（可重复传）：快评结果写在
    # outputs/results/decompose/，而训练产物在 outputs/results/formation_.../<run_tag>/
    # ⇒ 单一 glob 漏回传快评 JSON（pilot 首投实测漏回，红线5 证据链断）。
    # 2026-12-16 修正：同一条 scp 混传多个 glob，任一可选 glob 无匹配就整体 rc=1。
    # 改为逐个 glob 回传；失败时先 ssh 确认远端是否真的无匹配，确认无匹配才跳过。
    pulled_any = False
    for pattern in globs:
        ok = False
        for attempt in range(1, 4):
            argv = [scp, "-i", KEY, "-F", _EMPTY_CFG, "-o", "BatchMode=yes",
                    "-o", "ConnectTimeout=10", "-o", "StrictHostKeyChecking=accept-new",
                    f"root@{args.ip}:{pattern}", args.pull_dir]
            try:
                p = subprocess.run(argv, capture_output=True, text=True,
                                   timeout=getattr(args, "pull_timeout_s", 180),
                                   stdin=subprocess.DEVNULL)
                log(f"产物回传 {pattern}(第{attempt}/3次) rc={p.returncode} → {args.pull_dir} "
                    f"{p.stderr.strip()[:200]}")
                if p.returncode == 0:
                    pulled_any = True
                    ok = True
                    break
                remote = _remote_glob_matches(args.ip, pattern)
                if remote is False:
                    log(f"⚠️ 远端无可选产物匹配，跳过：{pattern}")
                    ok = True
                    break
            except subprocess.TimeoutExpired:
                log(f"⚠️ 产物回传 {pattern}(第{attempt}/3次)超时")
            time.sleep(10)
        if not ok:
            return False
    if not pulled_any:
        log("⚠️ 所有产物 glob 均无匹配，拒绝以空回传通过校验")
        return False
    if not _verify_pulled_sha256(args.pull_dir):
        return False
    return True


def _file_sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(4 * 1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _pull_snapshot(pull_dir):
    files = []
    for root, _, names in os.walk(pull_dir):
        for name in names:
            path = os.path.join(root, name)
            rel = os.path.relpath(path, pull_dir)
            files.append({
                "path": rel,
                "size": os.path.getsize(path),
                "sha256": _file_sha256(path),
            })
    return sorted(files, key=lambda item: item["path"])


def _pull_key(args, globs):
    payload = json.dumps({"ip": args.ip, "pull_glob": globs}, sort_keys=True)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _try_lock_file(path):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    f = open(path, "a+b")
    try:
        if os.name == "nt":
            import msvcrt
            f.seek(0, os.SEEK_END)
            if f.tell() == 0:
                f.write(b"\0")
                f.flush()
            f.seek(0)
            try:
                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError:
                f.close()
                return None
        else:
            import fcntl
            try:
                fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                f.close()
                return None
    except Exception:
        f.close()
        raise
    return f


def _unlock_file(f):
    try:
        if os.name == "nt":
            import msvcrt
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            fcntl.flock(f.fileno(), fcntl.LOCK_UN)
    finally:
        f.close()


def _acquire_pull_lock(path, wait_s):
    deadline = time.monotonic() + max(0, int(wait_s))
    while True:
        handle = _try_lock_file(path)
        if handle is not None:
            return handle
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return None
        time.sleep(min(5.0, remaining))


def _write_json_atomic(path, payload):
    tmp = f"{path}.{os.getpid()}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2)
    os.replace(tmp, path)


def _valid_pull_receipt(receipt_path, key):
    try:
        with open(receipt_path, encoding="utf-8") as f:
            receipt = json.load(f)
        if receipt.get("key") != key:
            return None
        source = receipt.get("source_dir")
        files = receipt.get("files")
        if not source or not os.path.isdir(source) or not isinstance(files, list) or not files:
            return None
        for item in files:
            rel = item.get("path")
            if not rel or os.path.isabs(rel) or ".." in rel.replace("\\", "/").split("/"):
                return None
            path = os.path.join(source, rel)
            if not os.path.isfile(path):
                return None
            if os.path.getsize(path) != item.get("size"):
                return None
            if _file_sha256(path) != item.get("sha256"):
                return None
        return receipt
    except Exception as exc:
        log(f"⚠️ 回传共享回执不可用：{exc!r}")
        return None


def _materialize_pull(source_dir, pull_dir, files):
    try:
        for item in files:
            src = os.path.join(source_dir, item["path"])
            dst = os.path.join(pull_dir, item["path"])
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            if (os.path.isfile(dst) and os.path.getsize(dst) == item["size"]
                    and _file_sha256(dst) == item["sha256"]):
                continue
            tmp = f"{dst}.closer_reuse_{os.getpid()}.tmp"
            try:
                shutil.copy2(src, tmp)
                if (os.path.getsize(tmp) != item["size"]
                        or _file_sha256(tmp) != item["sha256"]):
                    raise RuntimeError(f"reused copy digest mismatch: {item['path']}")
                os.replace(tmp, dst)
            finally:
                if os.path.exists(tmp):
                    os.remove(tmp)
        return True
    except Exception as exc:
        log(f"⚠️ 共享回执本地复用失败：{exc!r}")
        return False


def pull_artifacts(args):
    globs = list(args.pull_glob or [])
    if not globs or not args.pull_dir:
        return True
    receipt_path = getattr(args, "pull_receipt", "")
    if not receipt_path:
        return _pull_remote_only(args)
    os.makedirs(args.pull_dir, exist_ok=True)
    lock_handle = _acquire_pull_lock(
        receipt_path + ".lock", getattr(args, "pull_lock_wait_s", 900))
    if lock_handle is None:
        log("⚠️ 等待对侧 closer 回传锁超时，下一轮重试")
        return False
    try:
        key = _pull_key(args, globs)
        receipt = _valid_pull_receipt(receipt_path, key)
        if receipt is not None:
            if _materialize_pull(receipt["source_dir"], args.pull_dir, receipt["files"]):
                if _verify_pulled_sha256(args.pull_dir):
                    log(f"✅ 复用对侧已校验归档，免重复公网下载 → {args.pull_dir}")
                    return True
        if not _pull_remote_only(args):
            return False
        files = _pull_snapshot(args.pull_dir)
        if not files:
            log("⚠️ 回传目录空，拒绝发布共享回执")
            return False
        _write_json_atomic(receipt_path, {
            "key": key, "source_dir": os.path.abspath(args.pull_dir),
            "files": files,
            "created_at": datetime.now().isoformat(timespec="seconds"),
        })
        return True
    finally:
        _unlock_file(lock_handle)


def stop_instance(region, iid):
    """与 instance_state_aliyun_ecs.py --stop 完全同口径：StopCharging + 复核。

    幂等（2026-11-18 双活冗余）：先查状态，已 Stopped+StopCharging 直接视为成功，
    避免第二个 closer 重复发 StopInstance 抛错——双活任一存活即可收账。
    """
    from aliyunsdkcore.client import AcsClient
    from aliyunsdkcore.request import CommonRequest

    lines = [ln.strip() for ln in open(resolve_ak_file(), encoding="utf-8-sig").read().splitlines() if ln.strip()]
    client = AcsClient(lines[0], lines[1], region_id=region)

    def call(action, params):
        req = CommonRequest()
        req.set_accept_format("json")
        req.set_domain(f"ecs.{region}.aliyuncs.com")
        req.set_version("2014-05-26")
        req.set_action_name(action)
        req.set_method("POST")
        for k, v in params.items():
            req.add_query_param(k, v)
        return json.loads(client.do_action_with_exception(req))

    def describe():
        res = call("DescribeInstances", {"RegionId": region,
                                         "InstanceIds": json.dumps([iid])})
        it = res.get("Instances", {}).get("Instance", [])
        return (it[0].get("Status"), it[0].get("StoppedMode")) if it else ("", "")

    st, sm = describe()
    if st == "Stopped":
        log(f"实例已 Stopped（StoppedMode={sm}），幂等返回 "
            + ("✅ 已停费" if sm == "StopCharging" else "⚠️ 未停费口径！"))
        return sm == "StopCharging"

    call("StopInstance", {"RegionId": region, "InstanceId": iid,
                          "StoppedMode": "StopCharging", "ForceStop": "false"})
    for _ in range(30):
        st, sm = describe()
        if st == "Stopped":
            log(f"复核 Status=Stopped StoppedMode={sm} "
                + ("✅ 已停费" if sm == "StopCharging" else "⚠️ 未停费口径！"))
            return sm == "StopCharging"
        time.sleep(5)
    log("❌ 复核超时，请人工到控制台检查")
    return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--instance", required=True)
    ap.add_argument("--ip", required=True, help="开机公网 IP（closer 运行期实例应在 Running）")
    ap.add_argument("--deadline-min", type=int, required=True,
                    help="硬 deadline（分钟）；检测无关、到点必停")
    ap.add_argument("--marker", required=True)
    ap.add_argument("--abort-glob", action="append", default=[],
                    help="失败/破线标记的文件通配符（云端路径），出现即触发停机；"
                         "可给多个。例：/root/.../BREAK_LINE.txt /root/.../DEAD_*.txt")
    ap.add_argument("--log", required=True, help="本次运行独立日志（禁用共享日志）")
    ap.add_argument("--start-marker", required=True,
                    help="独立日志中本次运行的启动标记行；其之前的内容一律不匹配")
    ap.add_argument("--exit-pattern", required=True)
    ap.add_argument("--exit-min-count", type=int, default=1,
                    help="触发所需退出码行数下限；多阶段任务 = 阶段数（防第一条 EXIT 行即误判完成）")
    ap.add_argument("--quick-eval-log", default="",
                    help="【2026-11-21 §19.73】快评看护日志路径（读 `watch_start … every=N`）。")
    ap.add_argument("--quick-eval-dir", default="",
                    help="【2026-11-21 §19.73】快评结果目录（含 .quick_eval_done 标记）。"
                         "指定后：**在快评看护尚未写完 done 标记前，closer 不触发停机**"
                         "（避免训练一结束就把还在跑的整程快评杀掉）。")
    ap.add_argument("--pull-glob", action="append", default=[],
                    help="产物回传 glob；可重复传（多个路径各回传到 --pull-dir）")
    ap.add_argument("--pull-dir", default="")
    ap.add_argument("--pull-receipt", default="",
                    help="双活共享回执路径：先完成校验的一侧发布文件清单，另一侧本地复用")
    ap.add_argument("--pull-lock-wait-s", type=int, default=900)
    ap.add_argument("--poll-s", type=int, default=300)
    ap.add_argument("--pull-timeout-s", type=int, default=180,
                    help="单次产物回传超时秒数（大归档可在 config 里放宽）")
    ap.add_argument("--dry-run", action="store_true",
                    help="验证模式：完整走轮询/触发/产物回传链路，但【不调用停机 API】。"
                         "对训练实例做 closer 验证必须带此参数"
                         "（2026-11-18 12:14 事故：带真实参数的 1min deadline 测试"
                         "触发兜底停机，葬送 ep6 训练）")
    ap.add_argument("--self-log", default="",
                    help="closer 自身心跳日志路径（schtasks 场景 stdout 不可见，必须落盘自证）")
    ap.add_argument("--region", default=DEFAULT_REGION)
    args = ap.parse_args()
    if args.self_log:
        global SELF_LOG
        SELF_LOG = args.self_log
        os.makedirs(os.path.dirname(SELF_LOG) or ".", exist_ok=True)

    deadline = datetime.now() + timedelta(minutes=args.deadline_min)
    log(f"closer 启动：instance={args.instance} deadline={deadline.strftime('%F %T')} "
        f"poll={args.poll_s}s marker={args.marker}"
        + (" [dry-run：不会真正停机]" if args.dry_run else ""))

    unreachable = 0
    while datetime.now() < deadline:
        hit, why = trigger_met(args)
        if hit:
            pending = quick_eval_pending(args)
            if pending:
                # ⚠️ 快评还没跑完 ⇒ **不停机**（训练已结束但评估还在跑）
                log(f"触发信号命中（{why}），但{pending}")
                rc, _ = ssh(args.ip, "true", timeout=30)
                unreachable = unreachable + 1 if rc != 0 else 0
                time.sleep(args.poll_s)
                continue
            log(f"触发停机：{why}")
            pulled = pull_artifacts(args)
            if not pulled:
                log("⚠️ 产物回传/校验未通过，暂不停机，下一轮重试（deadline 仍兜底）")
                time.sleep(args.poll_s)
                continue
            if args.dry_run:
                log("CLOSEOUT_OK [dry-run] 验证命中触发链路，跳过停机 API，退出")
                return
            if stop_instance(args.region, args.instance):
                log("closer 收账完成 CLOSEOUT_OK，退出")
                return
            # 停费未确认（API 抖动/复核超时）→ 不退出，下一轮继续（幂等 StopInstance
            # 已保证重复调用安全）。这是"没停费就绝不收工"的最后防线。
            log("⚠️ 停机未确认 StopCharging，继续轮询重试（不收工）")
        rc, _ = ssh(args.ip, "true", timeout=30)
        unreachable = unreachable + 1 if rc != 0 else 0
        if unreachable >= 3:
            log(f"⚠️ ssh 连续 {unreachable} 次不可达（仅告警不停机，deadline 兜底）")
        log(f"轮询：未见触发信号（rc={rc} 不可达连计={unreachable}）")
        time.sleep(args.poll_s)

    log("触发停机：硬 deadline 到（检测无关兜底）")
    pulled = pull_artifacts(args)
    if not pulled:
        log("⚠️ 截止时产物回传/校验未通过；仍执行停机止血，产物保留在实例磁盘，人工恢复")
    if args.dry_run:
        log("CLOSEOUT_OK [dry-run] 验证命中 deadline 兜底链路，跳过停机 API，退出")
        return
    if stop_instance(args.region, args.instance):
        log("closer 收账完成 CLOSEOUT_OK，退出")
        return
    log("❌ deadline 到但停费未确认，进程继续存活等待下次 API 重试（wrapper 不死心）")
    # 不 return：保持进程存活 → wrapper 观察不到"收账完成"，不会误判正常退出。
    # 进入兜底轮询（此时 datetime.now() >= deadline，直接走触发分支）。
    while True:
        time.sleep(args.poll_s)
        pull_artifacts(args)
        if stop_instance(args.region, args.instance):
            log("closer 收账完成 CLOSEOUT_OK（deadline 后重试成功），退出")
            return


if __name__ == "__main__":
    main()
