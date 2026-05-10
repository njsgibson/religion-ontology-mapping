# config/ingest_schema_manager.py

import os
import datetime
import time
import requests
import pandas as pd
from urllib.parse import urlparse
from dotenv import load_dotenv

CONFIG_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(CONFIG_DIR) # <--- Absolute project root!
DICT_FILE = os.path.join(CONFIG_DIR, "data_dictionary.csv")

_seen_edges = set()

# --- Dynamic Prefix Registry Builder ---
KNOWN_PREFIXES = {}
_registry_path = os.path.join(CONFIG_DIR, "source_registry.csv")

if os.path.exists(_registry_path):
    try:
        _reg_df = pd.read_csv(_registry_path)
        for _, row in _reg_df.iterrows():
            prefix = str(row.get('Prefix', '')).strip()
            base_uri = str(row.get('Base_URI', '')).strip()
            if prefix and base_uri and base_uri.lower() != 'nan':
                # Strip protocol to make substring matching reliable
                clean_base = base_uri.replace('http://', '').replace('https://', '').rstrip('/')
                KNOWN_PREFIXES[clean_base] = prefix
    except Exception as e:
        print(f"[!] Warning: Could not dynamically load prefixes from source_registry.csv: {e}")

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
    df_registry = pd.read_csv(_registry_path) if os.path.exists(_registry_path) else pd.DataFrame()
    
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

def load_processed_edges(edge_file_path):
    """Reads the existing Edge file to build the state-tracking set for resumed crawls."""
    _seen_edges.clear() # Prevents Jupyter memory bleed between runs
    if os.path.exists(edge_file_path):
        try:
            df = pd.read_csv(edge_file_path, dtype=str)
            if all(col in df.columns for col in ['Subject_CURIE', 'Predicate_ID', 'Object_CURIE']):
                for _, row in df.iterrows():
                    sig = f"{row.get('Subject_CURIE', '')}|{row.get('Predicate_ID', '')}|{row.get('Object_CURIE', '')}"
                    _seen_edges.add(sig)
                print(f"[*] Loaded {len(_seen_edges)} existing edges into deduplication memory.")
        except Exception as e:
            print(f"[!] Error loading existing edges for deduplication: {e}")

# --- 4. Standardized Data Exporters ---
def write_node(row_data, file_path):
    """Formats and writes a single concept to the Node table."""
    final_row = {col: "" for col in NODE_COLUMN_ORDER}
    for key, value in row_data.items():
        if key in final_row:
            final_row[key] = str(value).strip() if value is not None else ""
            
    final_row['Extraction_Date'] = datetime.datetime.now().isoformat(timespec='seconds')
    pd.DataFrame([final_row])[NODE_COLUMN_ORDER].to_csv(
        file_path, mode='a', index=False, header=not os.path.isfile(file_path), encoding='utf-8-sig'
    )

def write_edge(edge_data, file_path, tool_name, source_version, provider_id="", author_id=""):
    """Formats, deduplicates, and writes a single relationship to the Edge table without altering raw data."""
    
    uri = edge_data.get('Object_URI', '')
    
    # 1. Dynamic CURIE Synthesis via Source Registry
    if not edge_data.get('Object_CURIE') and uri:
        resolved_prefix = None
        
        # Strip protocols purely for matching against the KNOWN_PREFIXES dictionary
        clean_target_uri = uri.replace('http://', '').replace('https://', '')
        
        # Check against the dynamically loaded registry
        for base_uri_frag, prefix in KNOWN_PREFIXES.items():
            if clean_target_uri.startswith(base_uri_frag):
                resolved_prefix = prefix
                break
        
        if resolved_prefix:
            concept_id = uri.split('/')[-1].split('#')[-1]
            edge_data['Object_CURIE'] = f"{resolved_prefix}:{concept_id}"
        else:
            # STRICT FALLBACK: If source is not in registry (or has a dirty URL), 
            # strictly output the full URI. No synthetic CURIEs are created.
            edge_data['Object_CURIE'] = uri

    # 2. Exact Edge Deduplication
    subj = edge_data.get('Subject_CURIE', '')
    pred = edge_data.get('Predicate_ID', '')
    obj = edge_data.get('Object_CURIE', '')
    
    edge_signature = f"{subj}|{pred}|{obj}"
    if edge_signature in _seen_edges:
        return False
    _seen_edges.add(edge_signature)

    # 3. Format and Write Row
    final_row = {col: "" for col in EDGE_COLUMN_ORDER}
    for key, value in edge_data.items():
        if key in final_row:
            final_row[key] = str(value).strip() if value is not None else ""
            
    final_row['Mapping_Tool'] = tool_name
    final_row['Mapping_Provider'] = provider_id
    final_row['Author_ID'] = author_id
    final_row['Subject_Source_Version'] = source_version
    
    # 4. Full ISO 8601 Timestamp
    final_row['Mapping_Date'] = datetime.datetime.now().isoformat(timespec='seconds')
    
    pd.DataFrame([final_row])[EDGE_COLUMN_ORDER].to_csv(
        file_path, mode='a', index=False, header=not os.path.isfile(file_path), encoding='utf-8-sig'
    )

    return True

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

# --- 6. Global Edge Mapping ---
GLOBAL_EDGE_MAPPING = {
    # SKOS Core
    'http://www.w3.org/2004/02/skos/core#broader': 'skos:broader',
    'skos:broader': 'skos:broader',
    'http://www.w3.org/2004/02/skos/core#narrower': 'skos:narrower',
    'skos:narrower': 'skos:narrower',
    'http://www.w3.org/2004/02/skos/core#related': 'skos:related',
    'skos:related': 'skos:related',
    'http://www.w3.org/2004/02/skos/core#exactMatch': 'skos:exactMatch',
    'skos:exactMatch': 'skos:exactMatch',
    'http://www.w3.org/2004/02/skos/core#closeMatch': 'skos:closeMatch',
    'skos:closeMatch': 'skos:closeMatch',
    'http://www.w3.org/2004/02/skos/core#broadMatch': 'skos:broadMatch',
    'skos:broadMatch': 'skos:broadMatch',
    'http://www.w3.org/2004/02/skos/core#narrowMatch': 'skos:narrowMatch',
    'skos:narrowMatch': 'skos:narrowMatch',
    
    # RDFS & OWL (Native Preservation)
    'http://www.w3.org/2000/01/rdf-schema#subClassOf': 'rdfs:subClassOf',
    'rdfs:subClassOf': 'rdfs:subClassOf',
    'http://www.w3.org/2000/01/rdf-schema#seeAlso': 'rdfs:seeAlso',
    'rdfs:seeAlso': 'rdfs:seeAlso',
    'http://www.w3.org/2002/07/owl#sameAs': 'owl:sameAs',
    'owl:sameAs': 'owl:sameAs',
    'http://www.w3.org/2002/07/owl#equivalentClass': 'owl:equivalentClass',
    'owl:equivalentClass': 'owl:equivalentClass',
    
    # Metadata Authority Description Schema (MADS - Library of Congress)
    # Mapped to SKOS equivalents
    'http://www.loc.gov/mads/rdf/v1#hasCloseExternalAuthority': 'skos:closeMatch',
    'http://www.loc.gov/mads/rdf/v1#hasExactExternalAuthority': 'skos:exactMatch',
    'http://www.loc.gov/mads/rdf/v1#hasBroaderExternalAuthority': 'skos:broadMatch',
    'http://www.loc.gov/mads/rdf/v1#hasNarrowerExternalAuthority': 'skos:narrowMatch',
    
    # Medical Subject Headings (MeSH - National Library of Medicine)
    'http://id.nlm.nih.gov/mesh/vocab#narrowerConcept': 'meshv:narrowerConcept',
    'http://id.nlm.nih.gov/mesh/vocab#relatedConcept': 'meshv:relatedConcept',
    'http://id.nlm.nih.gov/mesh/vocab#seeAlso': 'meshv:seeAlso',
    
    # Getty Vocabulary Program (GVP)
    'http://vocab.getty.edu/ontology#broaderExtended': 'gvp:broaderExtended',
    
    # Wikidata (Native Property Preservation)
    'P279': 'wdt:P279',
    'P2888': 'wdt:P2888',
    'P1709': 'wdt:P1709',
    'P460': 'wdt:P460',
    'P2250': 'wdt:P2250'
}