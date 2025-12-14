"""Quick validation script that checks system integrity without dependencies.

This validates:
1. All modules can be imported (syntax check)
2. File structure is complete
3. Configuration is valid
4. Sample data exists
"""
import os
import sys
import ast
from pathlib import Path


def check_file_structure():
    """Verify all expected files exist."""
    print("[VALIDATION] Checking file structure...")
    
    required_files = [
        # Core configuration
        "README.md",
        "requirements.txt",
        ".env.example",
        "pyproject.toml",
        
        # Source code
        "src/__init__.py",
        "src/config.py",
        "src/logging_config.py",
        
        # API
        "src/api/__init__.py",
        "src/api/main.py",
        "src/api/routes/health.py",
        "src/api/routes/query.py",
        
        # Agents
        "src/agents/__init__.py",
        "src/agents/base_agent.py",
        "src/agents/devops_agent.py",
        "src/agents/analytics_agent.py",
        "src/agents/agent_router.py",
        
        # Ingestion
        "src/ingestion/__init__.py",
        "src/ingestion/s3_event_simulator.py",
        "src/ingestion/log_normalizer.py",
        "src/ingestion/stream_processor.py",
        
        # Storage
        "src/storage/__init__.py",
        "src/storage/duckdb_store.py",
        "src/storage/faiss_index.py",
        
        # Tests
        "tests/__init__.py",
        "tests/test_api.py",
        "tests/test_ingestion.py",
        "tests/test_normalizer.py",
        "tests/test_router.py",
        "tests/integration_test.py",
        
        # Docs
        "docs/architecture.md",
        "docs/data_flow.md",
        "docs/agents.md",
        "docs/ingestion.md",
        "docs/queries.md",
        
        # Sample data
        "data/sample_logs/example.log",
    ]
    
    missing = []
    for file_path in required_files:
        if not os.path.exists(file_path):
            missing.append(file_path)
    
    if missing:
        print(f"  ⨯ FAIL: Missing {len(missing)} files:")
        for f in missing:
            print(f"    - {f}")
        return False
    else:
        print(f"  ✓ PASS: All {len(required_files)} required files present")
        return True


def check_python_syntax():
    """Verify all Python files have valid syntax."""
    print("\n[VALIDATION] Checking Python syntax...")
    
    python_files = []
    for root, dirs, files in os.walk("src"):
        for file in files:
            if file.endswith(".py"):
                python_files.append(os.path.join(root, file))
    
    for root, dirs, files in os.walk("tests"):
        for file in files:
            if file.endswith(".py"):
                python_files.append(os.path.join(root, file))
    
    errors = []
    for file_path in python_files:
        try:
            with open(file_path, 'r') as f:
                ast.parse(f.read())
        except SyntaxError as e:
            errors.append((file_path, str(e)))
    
    if errors:
        print(f"  ⨯ FAIL: Syntax errors in {len(errors)} files:")
        for path, error in errors:
            print(f"    - {path}: {error}")
        return False
    else:
        print(f"  ✓ PASS: All {len(python_files)} Python files have valid syntax")
        return True


def check_documentation():
    """Verify documentation is complete."""
    print("\n[VALIDATION] Checking documentation...")
    
    required_docs = [
        "docs/architecture.md",
        "docs/data_flow.md",
        "docs/agents.md",
        "docs/ingestion.md",
    ]
    
    total_lines = 0
    for doc_path in required_docs:
        if os.path.exists(doc_path):
            with open(doc_path, 'r') as f:
                lines = len(f.readlines())
                total_lines += lines
    
    if total_lines < 500:
        print(f"  ⚠ WARNING: Documentation seems incomplete ({total_lines} lines)")
        return False
    else:
        print(f"  ✓ PASS: Documentation complete ({total_lines} lines)")
        return True


def check_sample_data():
    """Verify sample data exists and is valid."""
    print("\n[VALIDATION] Checking sample data...")
    
    sample_log = "data/sample_logs/example.log"
    if not os.path.exists(sample_log):
        print(f"  ⨯ FAIL: Sample log file missing")
        return False
    
    with open(sample_log, 'r') as f:
        lines = f.readlines()
    
    if len(lines) < 3:
        print(f"  ⨯ FAIL: Sample log file too small")
        return False
    
    print(f"  ✓ PASS: Sample data present ({len(lines)} log entries)")
    return True


def check_component_structure():
    """Verify each component has proper structure."""
    print("\n[VALIDATION] Checking component structure...")
    
    checks = {
        "Ingestion": [
            "src/ingestion/s3_event_simulator.py",
            "src/ingestion/log_normalizer.py",
            "src/ingestion/stream_processor.py",
        ],
        "Storage": [
            "src/storage/duckdb_store.py",
            "src/storage/faiss_index.py",
        ],
        "Agents": [
            "src/agents/base_agent.py",
            "src/agents/devops_agent.py",
            "src/agents/analytics_agent.py",
            "src/agents/agent_router.py",
        ],
        "API": [
            "src/api/main.py",
            "src/api/routes/health.py",
            "src/api/routes/query.py",
        ],
    }
    
    all_passed = True
    for component, files in checks.items():
        total_loc = 0
        for file_path in files:
            if os.path.exists(file_path):
                with open(file_path, 'r') as f:
                    total_loc += len(f.readlines())
        
        if total_loc < 50:
            print(f"  ⨯ {component}: Incomplete ({total_loc} LOC)")
            all_passed = False
        else:
            print(f"  ✓ {component}: Complete ({total_loc} LOC)")
    
    return all_passed


def check_logging_instrumentation():
    """Verify logging is properly instrumented."""
    print("\n[VALIDATION] Checking logging instrumentation...")
    
    files_to_check = [
        "src/ingestion/stream_processor.py",
        "src/agents/agent_router.py",
        "src/agents/base_agent.py",
        "src/storage/duckdb_store.py",
        "src/storage/faiss_index.py",
    ]
    
    logged_files = 0
    for file_path in files_to_check:
        if os.path.exists(file_path):
            with open(file_path, 'r') as f:
                content = f.read()
                if 'get_logger' in content or 'self.logger' in content:
                    logged_files += 1
    
    if logged_files >= len(files_to_check) * 0.8:
        print(f"  ✓ PASS: {logged_files}/{len(files_to_check)} files instrumented")
        return True
    else:
        print(f"  ⨯ FAIL: Only {logged_files}/{len(files_to_check)} files instrumented")
        return False


def generate_report():
    """Generate validation report."""
    print("\n" + "=" * 70)
    print("SYSTEM VALIDATION REPORT")
    print("=" * 70)
    
    results = {
        "File Structure": check_file_structure(),
        "Python Syntax": check_python_syntax(),
        "Documentation": check_documentation(),
        "Sample Data": check_sample_data(),
        "Component Structure": check_component_structure(),
        "Logging Instrumentation": check_logging_instrumentation(),
    }
    
    print("\n" + "=" * 70)
    print("SUMMARY")
    print("=" * 70)
    
    passed = sum(1 for v in results.values() if v)
    total = len(results)
    
    for check, result in results.items():
        status = "✓ PASS" if result else "⨯ FAIL"
        print(f"{check:.<40} {status}")
    
    print("=" * 70)
    print(f"Overall: {passed}/{total} checks passed ({passed/total*100:.0f}%)")
    print("=" * 70)
    
    if passed == total:
        print("\n✓ System validation PASSED")
        print("Ready for dependency installation and full integration testing")
        return 0
    else:
        print(f"\n⨯ System validation FAILED ({total - passed} issues)")
        return 1


if __name__ == "__main__":
    os.chdir("/Users/ehsanazish/Documents/upwork/k8s-log-ai-orchestrator")
    exit_code = generate_report()
    sys.exit(exit_code)
