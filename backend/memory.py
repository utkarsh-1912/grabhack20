import json
import os
import time

MEMORY_FILE = "sage_memory.json"

class MemoryStore:
    def __init__(self):
        self.db = []
        self._load()
        
    def _load(self):
        if os.path.exists(MEMORY_FILE):
            try:
                with open(MEMORY_FILE, 'r') as f:
                    self.db = json.load(f)
            except:
                self.db = []
                
    def _save(self):
        with open(MEMORY_FILE, 'w') as f:
            json.dump(self.db, f, indent=2)
            
    def store_resolution(self, context_keywords: str, issue_description: str, resolution: str):
        """Save a resolved issue to memory."""
        entry = {
            "timestamp": time.time(),
            "keywords": context_keywords.lower(),
            "issue": issue_description,
            "resolution": resolution
        }
        self.db.append(entry)
        self._save()
        
    def search_historical_context(self, query: str) -> str:
        """Mock semantic search over historical resolutions."""
        if not self.db:
            return "No historical precedent found."
            
        query_words = set(query.lower().split())
        best_match = None
        max_overlap = 0
        
        for entry in self.db:
            entry_words = set(entry['keywords'].split())
            overlap = len(query_words.intersection(entry_words))
            if overlap > max_overlap:
                max_overlap = overlap
                best_match = entry
                
        # If overlap is found, return the history
        if best_match and max_overlap > 0:
            return f"Historical Precedent found:\nPast Issue: {best_match['issue']}\nPast Resolution: {best_match['resolution']}"
            
        return "No historical precedent found."
        
# Global instance
sage_memory = MemoryStore()
