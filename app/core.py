# app/core.py

import os
import json
import glob
import ast
from openai import OpenAI
from diff_match_patch import diff_match_patch
from .models import DebugResult, ChatRequest, ChatResponse
from dotenv import load_dotenv

# --- CONFIGURATION: TREE-SITTER LANGUAGE PACK ---
# Automatically supports ~170 languages (Python, Java, Rust, Go, etc.)
USE_TREE_SITTER = False
try:
    from tree_sitter_language_pack import get_parser
    USE_TREE_SITTER = True
except ImportError:
    pass

load_dotenv()

class ContextRetriever:
    """
    Scans the project directory to find files related to the code being debugged.
    Uses AST parsing to find exact imports and 'skeletonizes' files to save tokens.
    """
    def __init__(self, max_context_chars=50000):
        self.max_chars = max_context_chars

    def _get_imports(self, code: str) -> set:
        """Parses Python AST to find exact imported module names."""
        imported_modules = set()
        try:
            tree = ast.parse(code)
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        imported_modules.add(alias.name.split('.')[0])
                elif isinstance(node, ast.ImportFrom):
                    if node.module:
                        imported_modules.add(node.module.split('.')[0])
        except SyntaxError:
            pass 
        return imported_modules

    def _skeletonize_code(self, code: str) -> str:
        """Removes function bodies to save tokens, keeping only signatures."""
        lines = code.split('\n')
        skeleton = []
        for line in lines:
            stripped = line.strip()
            if stripped.startswith(('def ', 'class ', 'import ', 'from ', '@')):
                skeleton.append(line)
            elif stripped.endswith(':'): 
                pass
        return "\n".join(skeleton)
    
    def get_related_context(self, main_file_path: str, main_code: str) -> str:
        # SAFETY CHECK: If the file path is fake or doesn't exist, skip context.
        if not main_file_path or not os.path.exists(main_file_path):
            return "\n> [Context System]: No physical file found. Running in Single-File Mode (Related files ignored).\n"

    def get_related_context(self, main_file_path: str, main_code: str) -> str:
        if not os.path.exists(main_file_path): return ""
        
        project_root = os.path.dirname(os.path.abspath(main_file_path))
        imports = self._get_imports(main_code) 
        
        context_str = "\n--- RELATED FILES (Definitions Only) ---\n"
        current_chars = 0

        for root, _, files in os.walk(project_root):
            for file in files:
                name_no_ext, ext = os.path.splitext(file)
                if name_no_ext in imports and file != os.path.basename(main_file_path):
                    file_path = os.path.join(root, file)
                    try:
                        with open(file_path, 'r', encoding='utf-8') as f:
                            content = f.read()
                        skeleton = self._skeletonize_code(content)
                        entry = f"\n[File: {file} (Signatures)]\n```python\n{skeleton}\n```\n"
                        if current_chars + len(entry) < self.max_chars:
                            context_str += entry
                            current_chars += len(entry)
                    except Exception:
                        continue
        return context_str if current_chars > 0 else ""

class DebugEngine:
    def __init__(self):
        self.client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))
        self.dmp = diff_match_patch()
        self.retriever = ContextRetriever(max_context_chars=60000)

    def detect_language_and_parse(self, filename: str, code: str):
        ext = filename.split('.')[-1].lower()
        # Simplified mapping since the language pack handles most logic
        mapping = {
            "py": "python", "js": "javascript", "jsx": "javascript",
            "ts": "typescript", "tsx": "typescript", "java": "java",
            "c": "c", "h": "c", "cpp": "cpp", "hpp": "cpp",
            "cs": "c_sharp", "go": "go", "rs": "rust",
            "php": "php", "rb": "ruby", "lua": "lua",
            "swift": "swift", "kt": "kotlin", "sh": "bash",
            "html": "html", "css": "css", "sql": "sql",
            "json": "json", "yaml": "yaml", "xml": "xml"
        }
        
        lang_name = mapping.get(ext)
        if not lang_name:
            return "unknown", "AST Parsing Unavailable"

        if not USE_TREE_SITTER:
            return lang_name, "AST Parsing Unavailable (Library Missing)"

        try:
            parser = get_parser(lang_name)
            tree = parser.parse(bytes(code, "utf8"))
            return lang_name, str(tree.root_node)
        except Exception as e:
            return lang_name, f"AST Parsing Failed: {str(e)}"

    def process(self, filename: str, code: str, error_context: str = None) -> DebugResult:
        lang, ast_str = self.detect_language_and_parse(filename, code)
        
        # 1. High-Res AST (60k chars)
        safe_ast = ast_str[:60000] + "..." if len(ast_str) > 60000 else ast_str
        
        # 2. Fetch Project Context
        related_files_context = self.retriever.get_related_context(filename, code)

        # --- THE MERGED "FORENSIC AUDITOR V3" PROMPT ---
        system_prompt = f"""
        You are a "Senior Principal Forensic Code Auditor".
        Target Language: {lang}
        
        Your Goal: Detect subtle SYSTEM DESIGN bugs (Leaks, Zombies, Deadlocks).
        
        CONTEXT AWARENESS:
        You have been provided with 'RELATED FILES' (External Context). 
        Use them to verify function calls, class definitions, and types imported from other files.
        
        MANDATORY AUDIT CHECKLIST (You MUST verify each):
        1. [Control Flow]: INFINITE LOOP DETECTION. 
           - Does every 'while' loop have a guaranteed exit (incrementing counter)?
           
        2. [Type Safety]: Are inputs (JSON, user args) cast to the correct type?
           - Check against definitions in 'RELATED FILES'.
        
        3. [Data Persistence]: Is calculated data actually SAVED?
        
        4. [Concurrency]: Are there race conditions? 
           - Look for 'time.sleep' blocking Async functions (Deadly!).
           
        5. [Resource Limits - MEMORY LEAK]: 
           - Look for lists/dicts that append indefinitely (e.g. logs, history).
           - IF found, you MUST add a limit (e.g. keep last 1000 items).
           
        6. [Error Recovery - ZOMBIE TASKS]:
           - Look for 'try/except' blocks in Worker loops.
           - If a task crashes, is it explicitly marked as FAILED? 
           - If the exception is just logged, the task becomes a ZOMBIE. You MUST call the failure handler.
        
        Task:
        1. ANALYZE: Run the code mentally against the Checklist above, using Related Files for truth.
        2. THINK: Write down step-by-step reasoning for every violation found.
        3. FIX: Apply fixes to the code.
        
        AST Structure:
        {safe_ast}
        """

        # Construct the User Message
        user_content = f"Code to Debug (Main File):\n```\n{code}\n```"
        
        if related_files_context:
            user_content += f"\n{related_files_context}"
            
        if error_context:
            user_content += f"\n\nRuntime Error:\n{error_context}"

        user_prompt = f"""
        {user_content}

        Respond with this JSON structure (Strictly):
        {{
            "analysis_steps": [
                "1. Auditing Resource Limits: Found 'self.history.append'... No limit check. This is a Memory Leak.", 
                "2. Auditing Error Recovery: Worker loop catches exception but only logs it. Task remains PROCESSING forever (Zombie). Fixing..."
            ],
            "bug_type": "Category",
            "severity": "Critical|High|Medium|Low",
            "root_cause": "Technical explanation",
            "fix_explanation": "Summary of changes",
            "fixed_code": "FULL_VALID_CODE"
        }}
        """

        try:
            response = self.client.chat.completions.create(
                model="gpt-4o", 
                temperature=0.1, 
                response_format={"type": "json_object"},
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt}
                ]
            )

            content = response.choices[0].message.content
            data = json.loads(content)

            diffs = self.dmp.diff_main(code, data['fixed_code'])
            self.dmp.diff_cleanupSemantic(diffs)
            diff_html = self.dmp.diff_prettyHtml(diffs)

            return DebugResult(
                filename=filename,
                language=lang,
                original_code=code,
                fixed_code=data['fixed_code'],
                bug_type=data['bug_type'],
                severity=data['severity'],
                root_cause=data['root_cause'],
                fix_explanation=data['fix_explanation'],
                analysis_steps=data['analysis_steps'],
                diff_html=diff_html
            )
        
        except json.JSONDecodeError:
             return self._create_error_result(filename, lang, code, "AI Response was not valid JSON.")
        except Exception as e:
             return self._create_error_result(filename, lang, code, str(e))

    def chat(self, request: ChatRequest) -> ChatResponse:
        system_prompt = f"""
        You are an expert Coding Assistant. 
        User Question Context:
        ```
        {request.code_context}
        ```
        """
        messages = [{"role": "system", "content": system_prompt}]
        messages.extend(request.history)
        messages.append({"role": "user", "content": request.user_message})

        try:
            response = self.client.chat.completions.create(
                model="gpt-4o", 
                messages=messages
            )
            return ChatResponse(reply=response.choices[0].message.content)
        except Exception as e:
            return ChatResponse(reply=f"Error: {str(e)}")

    def _create_error_result(self, filename, lang, code, error_msg):
        return DebugResult(
            filename=filename,
            language=lang,
            original_code=code,
            fixed_code=code,
            bug_type="System Error",
            severity="Critical",
            root_cause=f"Processing Failed: {error_msg}",
            fix_explanation="No fix generated.",
            analysis_steps=["System Error encountered."],
            diff_html=None
        )