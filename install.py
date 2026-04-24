#!/bin/bash
"""
Self-Learning Loop v2.0.0 — 安装脚本
将 Skill 安装到目标 Agent 框架
"""

import sys
import shutil
from pathlib import Path

def install_to_workbuddy():
    """安装到 WorkBuddy"""
    workspace_skills = Path.cwd() / ".workbuddy" / "skills"
    target_dir = workspace_skills / "self-learning-loop"
    
    if target_dir.exists():
        print(f"⚠️  Skill 已存在：{target_dir}")
        response = input("是否覆盖？(y/N): ")
        if response.lower() != "y":
            print("❌ 安装已取消")
            return False
        shutil.rmtree(target_dir)
    
    # 复制 Skill 文件
    source_dir = Path(__file__).parent
    shutil.copytree(
        source_dir,
        target_dir,
        ignore=shutil.ignore_patterns("*.pyc", "__pycache__", "*.tmp")
    )
    
    print(f"✅ 已安装到 WorkBuddy：{target_dir}")
    return True

def install_to_openclaw():
    """安装到 OpenClaw"""
    openclaw_skills = Path.home() / ".openclaw" / "skills"
    target_dir = openclaw_skills / "self-learning-loop"
    
    if not openclaw_skills.exists():
        print(f"❌ OpenClaw skills 目录不存在：{openclaw_skills}")
        return False
    
    if target_dir.exists():
        print(f"⚠️  Skill 已存在：{target_dir}")
        response = input("是否覆盖？(y/N): ")
        if response.lower() != "y":
            print("❌ 安装已取消")
            return False
        shutil.rmtree(target_dir)
    
    # 复制 Skill 文件
    source_dir = Path(__file__).parent
    shutil.copytree(
        source_dir,
        target_dir,
        ignore=shutil.ignore_patterns("*.pyc", "__pycache__", "*.tmp")
    )
    
    print(f"✅ 已安装到 OpenClaw：{target_dir}")
    return True

def install_to_custom(path: str):
    """安装到自定义路径"""
    target_dir = Path(path) / "self-learning-loop"
    
    if target_dir.exists():
        print(f"⚠️  Skill 已存在：{target_dir}")
        response = input("是否覆盖？(y/N): ")
        if response.lower() != "y":
            print("❌ 安装已取消")
            return False
        shutil.rmtree(target_dir)
    
    # 复制 Skill 文件
    source_dir = Path(__file__).parent
    shutil.copytree(
        source_dir,
        target_dir,
        ignore=shutil.ignore_patterns("*.pyc", "__pycache__", "*.tmp")
    )
    
    print(f"✅ 已安装到自定义路径：{target_dir}")
    return True

def main():
    print("=" * 60)
    print("Self-Learning Loop v2.0.0 — 安装脚本")
    print("=" * 60)
    print()
    
    print("请选择安装目标：")
    print("  1. WorkBuddy (当前 workspace)")
    print("  2. OpenClaw (~/.openclaw/skills/)")
    print("  3. 自定义路径")
    print("  4. 退出")
    print()
    
    choice = input("选择 (1-4): ").strip()
    
    if choice == "1":
        success = install_to_workbuddy()
    elif choice == "2":
        success = install_to_openclaw()
    elif choice == "3":
        path = input("请输入目标路径：").strip()
        success = install_to_custom(path)
    elif choice == "4":
        print("❌ 安装已取消")
        sys.exit(0)
    else:
        print("❌ 无效选择")
        sys.exit(1)
    
    if success:
        print()
        print("📊 后续步骤：")
        print("  1. 重启 Agent 框架（使 Skill 生效）")
        print("  2. 验证安装：向 Agent 发送复杂任务（5+ 工具调用）")
        print("  3. 观察 Agent 是否主动创建 Skill")
        print()
        print("✅ 安装完成！")
    else:
        print()
        print("❌ 安装失败")

if __name__ == "__main__":
    main()
