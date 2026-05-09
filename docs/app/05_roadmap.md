## Known Issues and Roadmap

While every effort is made to accurately extract, normalize, and categorize data from these source ontologies, the scale and structural diversity of these systems make errors and issues likely! Known issues and planned development is described here for transparency. 

### Known data and ingestion issues

* **consistency in `Parent_ID`s**: The `Parent_ID` element may not be consistently extracted as a base Concept_ID (e.g., instead as a CURIE). 
* **category murkiness**:
  * "religious other" is a grab bag of interesting things that likely should be considered further, e.g., religious experiences, strength of religious commitment, and so on.
  * "buildings" and "material" overlap somewhat (e.g., considering rooms or architectural elements), suggesting a merger is worth considering.
  * concepts for symbols (e.g., "Mandala", "sigils") are likely inconsistently split between "material" and "religious other".
* **source idiosyncracies**: Some sources are not ontologically coherent. For example, DRH includes within its religious groups trees various concepts that probably belong as texts or practices. I have generally tried to categorize in ways that preserve the spirit of the source, e.g., all concepts in HL7 v3 are categorized as "identities", even though several ("divination", "gnosis", "meditation", "veda") might have otherwise reasonably been categorized in some other way.
* **duplication of polyhierarchical concepts in Source Hierarchy Browser**: at present, concepts with multiple parents show up more than once in visualizations. For example, in MeSH, "Magic" is a child of "Spiritual Therapies" and of "Superstitions"; this means that in visualizations, "Magic"--and its descendents--are represented in more than one location. Depending on your perspective, this is either a feature or a bug; I'm still on the fence.

### Roadmap and planned enhancements
* **ingesting all semantic triples**: At present the ingestion approach involves flattening out the graphs into a single table with one row per concept. This requires forcing multiple parents, synonyms, and crosswalks into a single cell for their respective columns by using pipes as separators (e.g., "prayer wheel | wheels, prayer | praying-wheels"). This is fine for the current exploration tools, but limits some other potential use cases. To provide more flexibility for future tool development and other use cases, it may be helpful to create an additional table that has one row for every RDF triple for each concept in the main dataset. This would involve some substantial updating of the existing ingestion scripts.
* **adding additional sources**: There are many more ontologies and taxonomies containing religion-related concepts. Please contact me if there are particular sources that you would like me to prioritize. Likely next sources to be added include the UNESCO Thesaurus, the EU Multilingual Thesaurus (EuroVoc), the Thesaurus Sozialwissenschaften (TheSoz), and the Gemeinsame Normdatei (Integrated Authority File; GND).

* **add ability to browse to broader or narrower concepts**: Within the Concept Search tool, it could be helpful to see the names of broader or narrower concepts and also to click through to them while staying within the search interface.
* **adding additional exploration tools or features**: For example, adding a fuzzy search option to the Concept Explorer.
* **semantic alignment**: This application represents the exploratory phase of a broader project intended to enable semantic mapping of crosswalks across ontologies. We intend to work with a broad user group to develop a Simple Standard for Sharing Ontology Mappings (SSSOM) pipeline to formally map these vocabularies to each other (e.g., to assert that an AAT concept is an `exactMatch` or `closeMatch` to a DRH concept).

### Reporting issues
If you spot bugs, an anomaly in the data, a broken link, or unexpected behavior in the exploration tools, please help us improve the dataset by opening an issue on our [GitHub repository](https://github.com/njsgibson/religion-ontology-mapping) or by contacting the project maintainer.