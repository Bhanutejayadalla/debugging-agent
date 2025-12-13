import argparse
import sys
import os
from rich.console import Console
from rich.panel import Panel
from rich.syntax import Syntax
from rich.markdown import Markdown

# Ensure app imports work
sys.path.append(os.getcwd())

from app.core import DebugEngine
from app.models import ChatRequest

console = Console()
engine = DebugEngine()

def run_chat_session(code_context):
    """
    Interactive loop for chatting about the code.
    """
    history = []
    console.print("\n[bold yellow]--- Interactive Chat Mode ---[/bold yellow]")
    console.print("[dim]Ask questions like 'Why is that line wrong?' or 'Explain the fix'. Type 'exit' to quit.[/dim]\n")

    while True:
        try:
            user_input = console.input("[bold green]You > [/bold green]")
            if user_input.lower() in ["exit", "quit", "q"]:
                console.print("[bold yellow]Exiting chat.[/bold yellow]")
                break
            
            # Prepare Request
            req = ChatRequest(
                code_context=code_context,
                user_message=user_input,
                history=history
            )

            # Get Answer (Direct call to engine for CLI simplicity)
            with console.status("Agent is thinking...", spinner="dots"):
                response = engine.chat(req)

            # Display Answer
            console.print(Panel(Markdown(response.reply), title="Agent", border_style="blue"))
            
            # Update History (keep context for next turn)
            history.append({"role": "user", "content": user_input})
            history.append({"role": "assistant", "content": response.reply})
            console.print("") # spacing

        except KeyboardInterrupt:
            break
        except Exception as e:
            console.print(f"[bold red]Error: {e}[/bold red]")

def main():
    parser = argparse.ArgumentParser(description="Debug Agent CLI")
    
    # Make 'file' optional (nargs='?') so we can use --code or stdin instead
    parser.add_argument("file", nargs="?", help="Path to file", default=None)
    parser.add_argument("--code", help="Raw code string to debug", default=None)
    parser.add_argument("--error", help="Error message", default=None)
    
    args = parser.parse_args()

    code = ""
    filename = "cli_input.py" # Default virtual filename

    # --- 1. DETERMINE INPUT SOURCE ---
    if args.file:
        # Mode A: Read from File (Physical Disk)
        if not os.path.exists(args.file):
            console.print(f"[bold red]Error: File '{args.file}' not found.[/]")
            return
        filename = args.file
        try:
            with open(args.file, "r", encoding="utf-8") as f:
                code = f.read()
        except Exception as e:
            console.print(f"[bold red]Error reading file: {e}[/]")
            return

    elif args.code:
        # Mode B: Read from CLI Flag (Virtual)
        code = args.code
        filename = "raw_cli_input.py"

    else:
        # Mode C: Read from Stdin (Interactive Paste)
        console.print("[bold yellow]No file provided. Paste your code below (Press Ctrl+D to finish):[/]")
        try:
            code = sys.stdin.read()
            filename = "stdin_input.py"
        except KeyboardInterrupt:
            return

    # --- 2. VALIDATION ---
    if not code.strip():
        console.print("[bold red]No code provided. Exiting.[/]")
        return

    # --- 3. EXECUTION ---
    try:
        with console.status("[bold red]Analyzing Bug (Chain of Thought)..."):
            # The engine processes the code. 
            # Note: Because we modified ContextRetriever in the previous step, 
            # it will safely skip disk scanning if 'filename' doesn't exist.
            result = engine.process(filename, code, args.error)

        # --- 4. REPORTING ---
        
        # Report Header
        color = "red" if result.severity in ["Critical", "High"] else "yellow"
        console.print(Panel(f"[bold {color}]BUG FOUND: {result.bug_type}[/]", title=f"Severity: {result.severity}"))

        # Display "Thinking" Steps (Visualizing the AI's Logic)
        if hasattr(result, 'analysis_steps') and result.analysis_steps:
            console.print("\n[bold cyan]Agent Analysis & Reasoning:[/]")
            for i, step in enumerate(result.analysis_steps, 1):
                console.print(f"[cyan]{i}.[/] {step}")
            console.print("")

        # Root Cause
        console.print(Panel(result.root_cause, title="Root Cause", border_style=color))
        
        # Fixed Code Display
        console.print("\n[bold green]Fixed Code:[/]")
        console.print(Syntax(result.fixed_code, result.language, theme="monokai", line_numbers=True))

        # --- 5. INTERACTIVE CHAT ---
        run_chat_session(code_context=result.fixed_code)

    except Exception as e:
        console.print(f"[bold red]System Error: {e}")

if __name__ == "__main__":
    main()