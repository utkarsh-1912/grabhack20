import re
from abc import ABC, abstractmethod
from typing import List, Dict, Any

class BaseLanguageParser(ABC):
    @abstractmethod
    def extract_dependencies(self, diff: str) -> List[str]:
        """Extract language-specific dependencies from the diff."""
        pass
    
    @abstractmethod
    def has_test_coverage(self, diff: str) -> bool:
        """Check if the diff contains relevant test changes."""
        pass

class PythonParser(BaseLanguageParser):
    def extract_dependencies(self, diff: str) -> List[str]:
        deps = []
        for line in diff.split('\n'):
            if line.startswith('+import ') or line.startswith('+from '):
                deps.append(line.strip()[1:])
        return deps
        
    def has_test_coverage(self, diff: str) -> bool:
        return 'def test_' in diff or 'import pytest' in diff or 'import unittest' in diff

class GoParser(BaseLanguageParser):
    def extract_dependencies(self, diff: str) -> List[str]:
        deps = []
        in_import = False
        for line in diff.split('\n'):
            if line.startswith('+import ('):
                in_import = True
            elif in_import and line.startswith('+)'):
                in_import = False
            elif in_import and line.startswith('+') and '"' in line:
                deps.append(line.strip()[1:].strip().strip('"'))
            elif line.startswith('+import ') and '"' in line:
                deps.append(line.strip()[1:].replace('import ', '').strip().strip('"'))
        return deps
        
    def has_test_coverage(self, diff: str) -> bool:
        return 'func Test' in diff or '"testing"' in diff

class JSParser(BaseLanguageParser):
    def extract_dependencies(self, diff: str) -> List[str]:
        deps = []
        for line in diff.split('\n'):
            if line.startswith('+import ') or (line.startswith('+') and 'require(' in line):
                # Basic heuristic extraction
                match = re.search(r'[\'"]([^\'"]+)[\'"]', line)
                if match:
                    deps.append(match.group(1))
        return deps
        
    def has_test_coverage(self, diff: str) -> bool:
        return 'describe(' in diff or 'it(' in diff or 'test(' in diff or '.spec.' in diff or '.test.' in diff

class ParserRegistry:
    def __init__(self):
        self.parsers = {
            'python': PythonParser(),
            'go': GoParser(),
            'js': JSParser(),
            'ts': JSParser(), # TypeScript uses JS parser for now
            'jsx': JSParser(),
            'tsx': JSParser()
        }
        
    def parse(self, diff: str) -> Dict[str, Any]:
        """Analyzes a diff and returns a polymorphic workspace registry."""
        detected_languages = set()
        all_deps = set()
        has_tests = False
        
        lines = diff.split('\n')
        current_file = ""
        
        for line in lines:
            if line.startswith('+++ b/'):
                current_file = line[6:]
                ext = current_file.split('.')[-1].lower()
                if ext in self.parsers:
                    detected_languages.add(ext)
        
        # We run parsers for all detected languages
        for lang in detected_languages:
            parser = self.parsers[lang]
            deps = parser.extract_dependencies(diff)
            all_deps.update(deps)
            if parser.has_test_coverage(diff):
                has_tests = True
                
        return {
            "detected_languages": list(detected_languages),
            "resolved_dependencies": list(all_deps),
            "has_tests": has_tests
        }
