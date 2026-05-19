"""Tools package."""
from tools.base import BaseTool, ToolResult, run_subprocess
from tools.file_analysis import AutoTriage, FileInfo, HexDump, EntropyCheck
from tools.code_exec import PythonREPL
from tools.crypto import RSAAttack, Z3Solve, XORBruteforce, DetectCipher, EncodingCascade, HashCrack, VigenereCrack

__all__ = [
    "BaseTool", "ToolResult", "run_subprocess",
    "AutoTriage", "FileInfo", "HexDump", "EntropyCheck",
    "PythonREPL", "RSAAttack", "Z3Solve", "XORBruteforce",
    "DetectCipher", "EncodingCascade", "HashCrack", "VigenereCrack",
]
