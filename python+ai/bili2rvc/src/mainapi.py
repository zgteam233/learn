#!/usr/bin/env python3

#
# Created by wsnzg6 on 2026/11/24.
# Copyright(c) 2026 ZGTeam233.
#

from preproc import download_video, extract_audio, separate_vocals
from gradio_client import Client
from config import RVC_API, FINAL_OUTPUT
from rvcapi import get_models, load_rvc_model, rvc_convert
from finish import mix_audio, cleanup
from config import CHECKPOINT, VIDEO, AUDIO, VOCAL, NOVOCALS, OUTPUT, FINAL_OUTPUT
import json


# ==================== 主流程 ====================

def checkpoint_args(args):
    return {
        "url": args.url,
        "model": args.model,
        "index": args.index,
        "pitch": args.pitch,
        "index_rate": args.index_rate,
        "rms": args.rms,
        "protect": args.protect,
        "vocal_volume": args.vocal_volume,
        "bgm_volume": args.bgm_volume,
        "f0_method": args.f0_method,
        "speaker_id": args.speaker_id,
    }


def load_checkpoint():
    if not CHECKPOINT.is_file():
        return None

    try:
        with CHECKPOINT.open("r", encoding="utf-8") as file:
            data = json.load(file)
        if isinstance(data, dict) and isinstance(data.get("completed"), list):
            return data
    except (json.JSONDecodeError, OSError) as error:
        print(f"警告：断点文件无法读取，将重新开始：{error}")

    return None


def save_checkpoint(completed, args):
    data = {
        "version": 1,
        "args": checkpoint_args(args),
        "completed": completed,
    }

    try:
        CHECKPOINT.write_text(
            json.dumps(data, ensure_ascii=False, indent=2),
            encoding="utf-8"
        )
    except OSError as error:
        print(f"警告：无法保存断点：{error}")


def clear_checkpoint():
    try:
        if CHECKPOINT.is_file():
            CHECKPOINT.unlink()
    except OSError as error:
        print(f"警告：无法删除断点文件：{error}")


def can_resume_stage(state, stage, required_files):
    if not state:
        return False
    return stage in state.get("completed", []) and all(
        path.is_file() for path in required_files
    )


def bili2rvc(args):

    if not args.url.startswith(("http://", "https://")):
        print("ERROR: 无效的视频链接")
        return False

    print("\n========== Bili2RVC ==========\n")

    resume = getattr(args, "resume", False)
    state = load_checkpoint() if resume else None

    if resume:
        if state and state.get("args") == checkpoint_args(args):
            print("已加载断点，将跳过已完成且文件仍存在的阶段")
        elif state:
            print("断点参数与本次参数不一致，将重新开始")
            clear_checkpoint()
            state = None
        else:
            print("未找到可用断点，将正常开始")

    completed = list(state.get("completed", [])) if state else []

    try:
        # 1. 下载视频
        if can_resume_stage(state, "download", [VIDEO]):
            print("跳过视频下载：断点及 input.mp4 均有效")
        else:
            if not download_video(args.url):
                return False
            if "download" not in completed:
                completed.append("download")
            save_checkpoint(completed, args)

        # 2. 提取音频
        if can_resume_stage(state, "extract", [AUDIO]):
            print("跳过音频提取：断点及 output.aac 均有效")
        else:
            if not extract_audio():
                return False
            if "extract" not in completed:
                completed.append("extract")
            save_checkpoint(completed, args)

        # 3. Demucs 分离人声
        if can_resume_stage(state, "separate", [VOCAL, NOVOCALS]):
            print("跳过人声分离：断点及分离文件均有效")
        else:
            if not separate_vocals():
                return False
            if "separate" not in completed:
                completed.append("separate")
            save_checkpoint(completed, args)

        # 4. 连接 RVC
        print("正在连接 RVC API...")
        client = Client(RVC_API)

        # 5. 列出模型
        if args.list_models:
            models = get_models(client)

            print("\n可用模型：")
            for model in models:
                print(f"  - {model}")

            return True

        # 6. 加载模型
        if not load_rvc_model(client, args):
            return False

        # 7. RVC 转换
        if can_resume_stage(state, "convert", [OUTPUT]):
            print("跳过 RVC 转换：断点及 output.wav 均有效")
        else:
            if not rvc_convert(client, args):
                return False
            if "convert" not in completed:
                completed.append("convert")
            save_checkpoint(completed, args)

        # 8. 混合人声与伴奏
        if can_resume_stage(state, "mix", [FINAL_OUTPUT]):
            print("跳过音频混合：断点及 final.wav 均有效")
        else:
            if not mix_audio(args):
                return False
            if "mix" not in completed:
                completed.append("mix")
            save_checkpoint(completed, args)

        # 9. 清理临时文件
        if not args.no_cleanup:
            cleanup()
        clear_checkpoint()

        print("\n========== 处理完成 ==========")
        print(f"最终输出：{FINAL_OUTPUT}")

        return True

    except KeyboardInterrupt:
        print("\n用户取消操作")
        return False

    except Exception as e:
        print(f"\nERROR: 程序异常：{e}")
        return False