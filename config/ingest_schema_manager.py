# config/ingest_schema_manager.py

import os
import datetime
import time
import requests
import pandas as pd
from dotenv import load_dotenv

CONFIG_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(CONFIG_DIR) # <--- Absolute project root!
DICT_FILE = os.path.join(CONFIG_DIR, "data_dictionary.csv")

# --- 1. Dynamic Schema Configuration ---
def get_schema(layer_target):
    """Dynamically loads the target schema from the data dictionary."""
    fallback_nodes = [
        "Source_System", "Primary_Label", "CURIE", "Formal_Label", 
        "Concept_Type", "Hierarchy_Path", "Synonyms", "Description", 
        "Parent_IDs", "Concept_ID", "URI", "Has_Translation", 
        "Status", "Source_Version", "Extraction_Date"
    ]
    fallback_edges = [
        "Subject_CURIE", "Subject_Label", "Predicate_ID", "Object_CURIE", 
        "Object_Label", "Object_URI", "Mapping_Justification", "Mapping_Provider", 
        "Mapping_Tool", "Author_ID", "Mapping_Date", "Mapping_Comment", 
        "Subject_Source_Version"
    ]

    try:
        if not os.path.exists(DICT_FILE):
            return fallback_nodes if layer_target == 'node_all' else fallback_edges
            
        df = pd.read_csv(DICT_FILE)
        mask = df['Pipeline_Layer'].astype(str).str.strip().str.lower() == layer_target
        cols = df[mask]['Column_Name'].tolist()
        return cols if cols else (fallback_nodes if layer_target == 'node_all' else fallback_edges)
        
    except Exception as e:
        print(f"[!] CRITICAL: Error loading schema for {layer_target}: {e}")
        return fallback_nodes if layer_target == 'node_all' else fallback_edges

NODE_COLUMN_ORDER = get_schema('node_all')
EDGE_COLUMN_ORDER = get_schema('edge_all')

# --- 2. Centralized Pipeline Initialization ---
def initialize_pipeline(prefix, fallback_name="Unknown Source"):
    """
    Handles all environment loading, directory creation, path mapping, 
    and registry lookups in a single call.
    """
    load_dotenv(os.path.join(CONFIG_DIR, ".env"))
    
    # Paths are now mathematically locked to the project root
    dirs = {
        'nodes': os.path.join(PROJECT_ROOT, "data", "raw", "nodes"),
        'edges': os.path.join(PROJECT_ROOT, "data", "raw", "edges"),
        'candidates': os.path.join(PROJECT_ROOT, "data", "interim", "candidates"),
        'logs': os.path.join(PROJECT_ROOT, "data", "interim", "logs", "errors"),
        'external': os.path.join(PROJECT_ROOT, "data", "external")
    }
    
    for d in dirs.values():
        os.makedirs(d, exist_ok=True)
        
    prefix_lower = prefix.lower()
    paths = {
        'node_file': os.path.join(dirs['nodes'], f"raw_{prefix_lower}.csv"),
        'edge_file': os.path.join(dirs['edges'], f"raw_edges_{prefix_lower}.csv"),
        'candidate_file': os.path.join(dirs['candidates'], f"{prefix_lower}_lateral_candidates.csv"),
        'hard_failure_file': os.path.join(dirs['logs'], f"{prefix_lower}_hard_failures.csv")
    }
    
    # Registry Lookup
    registry_path = os.path.join(CONFIG_DIR, "source_registry.csv")
    df_registry = pd.read_csv(registry_path) if os.path.exists(registry_path) else pd.DataFrame()
    
    if not df_registry.empty and prefix in df_registry['Prefix'].values:
        registry_data = df_registry[df_registry['Prefix'] == prefix].iloc[0].fillna("").to_dict()
    else:
        print(f"\n[!] Notice: '{prefix}' not found in registry. Auto-creating a stub row.")
        registry_data = {"Prefix": prefix, "Source_Name": fallback_name, "Base_URI": "", "Version": ""}
    
    return {
        "dirs": dirs,
        "paths": paths,
        "registry": registry_data,
        "contact_email": os.getenv("CONTACT_EMAIL", "anonymous@example.com"),
        "author_orcid": os.getenv("AUTHOR_ORCID", "")
    }

# --- 3. State Management ---
def load_processed_ids(node_file_path):
    """Reads the existing Node file to build the state-tracking set for resumed crawls."""
    if os.path.exists(node_file_path):
        df = pd.read_csv(node_file_path, dtype={'Concept_ID': str, 'URI': str})
        if list(df.columns) != NODE_COLUMN_ORDER:
            print(f"[!] Schema mismatch detected. Deleting outdated {os.path.basename(node_file_path)}...")
            os.remove(node_file_path)
            return set()
        
        if 'URI' in df.columns and not df['URI'].isnull().all():
            return set(df['URI'].dropna().tolist())
        elif 'Concept_ID' in df.columns:
            return set(df['Concept_ID'].dropna().tolist())
            
    return set()

# --- 4. Standardized Data Exporters ---
def write_node(row_data, file_path):
    """Formats and writes a single concept to the Node table."""
    final_row = {col: "" for col in NODE_COLUMN_ORDER}
    for key, value in row_data.items():
        if key in final_row:
            final_row[key] = str(value).strip() if value is not None else ""
            
    final_row['Extraction_Date'] = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    pd.DataFrame([final_row])[NODE_COLUMN_ORDER].to_csv(
        file_path, mode='a', index=False, header=not os.path.isfile(file_path), encoding='utf-8-sig'
    )

def write_edge(edge_data, file_path, tool_name, source_version, provider_id="", author_id=""):
    """Formats and writes a single relationship to the Edge table."""
    final_row = {col: "" for col in EDGE_COLUMN_ORDER}
    for key, value in edge_data.items():
        if key in final_row:
            final_row[key] = str(value).strip() if value is not None else ""
            
    final_row['Mapping_Tool'] = tool_name
    final_row['Mapping_Provider'] = provider_id
    final_row['Author_ID'] = author_id
    final_row['Subject_Source_Version'] = source_version
    final_row['Mapping_Date'] = datetime.date.today().strftime('%Y-%m-%d')
    
    pd.DataFrame([final_row])[EDGE_COLUMN_ORDER].to_csv(
        file_path, mode='a', index=False, header=not os.path.isfile(file_path), encoding='utf-8-sig'
    )

# --- 5. Global API & RDF Utilities ---
def fetch_with_retries(url, headers=None, params=None, max_retries=3, timeout=30):
    """Standardized exponential backoff wrapper for API GET requests."""
    for attempt in range(1, max_retries + 1):
        try:
            res = requests.get(url, headers=headers, params=params, timeout=timeout)
            if res.status_code == 200:
                return res.json()
            elif res.status_code == 404:
                return None
            elif res.status_code == 429:
                print(f"\n  [!] Rate limited (429). Backing off for {2 ** attempt} seconds...")
        except requests.exceptions.RequestException:
            pass
        time.sleep(2 ** attempt)
    return None

def get_rdf_english_value(graph, subject_node, predicate):
    """Extracts strictly English (@en) or untagged strings from an rdflib Graph."""
    values = []
    has_translation = ""
    for obj in graph.objects(subject_node, predicate):
        if hasattr(obj, 'language'):
            if obj.language == 'en' or obj.language is None:
                values.append(str(obj).strip())
            else:
                has_translation = "yes"
        else:
            values.append(str(obj).strip())
            
    clean_values = list(set(values))
    primary_str = " | ".join(clean_values) if clean_values else ""
    return primary_str, has_translation