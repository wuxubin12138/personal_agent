"""Arithmetic shared by the calculator labs."""

import ast
import math
import operator


BINARY = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
          ast.Div: operator.truediv, ast.FloorDiv: operator.floordiv, ast.Mod: operator.mod,
          ast.Pow: operator.pow}
UNARY = {ast.UAdd: operator.pos, ast.USub: operator.neg}


def calculate(expression: str) -> int | float:
    if len(expression) > 256:
        raise ValueError("expression too large")

    def evaluate(node):
        # 只解释算术节点，拒绝函数、变量、属性访问等 Python 语法。
        if isinstance(node, ast.Constant) and type(node.value) in (int, float):
            result = node.value
        elif isinstance(node, ast.UnaryOp) and type(node.op) in UNARY:
            result = UNARY[type(node.op)](evaluate(node.operand))
        elif isinstance(node, ast.BinOp) and type(node.op) in BINARY:
            left, right = evaluate(node.left), evaluate(node.right)
            if isinstance(node.op, ast.Pow) and abs(right) > 16:
                raise ValueError("exponent out of range")
            result = BINARY[type(node.op)](left, right)
        else:
            raise ValueError("expected an arithmetic expression")
        if type(result) not in (int, float) or not math.isfinite(result) or abs(result) > 10**100:
            raise ValueError("numeric result out of range")
        return result

    try:
        return evaluate(ast.parse(expression.strip(), mode="eval").body)
    except (ArithmeticError, SyntaxError, RecursionError):
        raise ValueError("invalid arithmetic expression") from None
