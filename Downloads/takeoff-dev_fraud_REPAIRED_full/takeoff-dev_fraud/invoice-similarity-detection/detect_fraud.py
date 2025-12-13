#!/usr/bin/env python3
"""
Invoice Fraud Detection Tool
Detects similar invoices using perceptual hashing (pHash, dHash, aHash)
"""

import argparse
import json
import logging
import sys
from pathlib import Path
from typing import Dict, List, Tuple, Optional, Set
from dataclasses import dataclass, asdict
from collections import defaultdict
import time

try:
    from PIL import Image
    import imagehash
    from pdf2image import convert_from_path
except ImportError as e:
    print(f"Error: Missing required dependency: {e}")
    print("Please install requirements: pip install -r requirements.txt")
    sys.exit(1)


# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


@dataclass
class DocumentHash:
    """Store hash information for a document"""
    filename: str
    phash: Optional[str] = None
    dhash: Optional[str] = None
    ahash: Optional[str] = None
    error: Optional[str] = None


@dataclass
class Cluster:
    """Represents a cluster of similar documents"""
    cluster_id: int
    size: int
    similarity_score: float
    documents: List[str]
    hash_distances: List[List[int]]


@dataclass
class Report:
    """Final fraud detection report"""
    summary: Dict
    clusters: List[Dict]
    processing_time: float
    hash_type_used: str


class ImagePreprocessor:
    """Handles image normalization and PDF conversion"""

    TARGET_WIDTH = 800

    @staticmethod
    def convert_pdf_to_image(pdf_path: Path) -> Optional[Image.Image]:
        """Convert first page of PDF to PIL Image"""
        try:
            images = convert_from_path(pdf_path, first_page=1, last_page=1, dpi=150)
            if images:
                return images[0]
            return None
        except Exception as e:
            logger.error(f"Failed to convert PDF {pdf_path}: {e}")
            return None

    @staticmethod
    def normalize_image(image: Image.Image) -> Image.Image:
        """Normalize image: resize to fixed width and convert to grayscale"""
        # Calculate new height maintaining aspect ratio
        aspect_ratio = image.height / image.width
        new_height = int(ImagePreprocessor.TARGET_WIDTH * aspect_ratio)

        # Resize and convert to grayscale
        resized = image.resize((ImagePreprocessor.TARGET_WIDTH, new_height), Image.Resampling.LANCZOS)
        grayscale = resized.convert('L')

        return grayscale

    @staticmethod
    def load_and_preprocess(file_path: Path) -> Optional[Image.Image]:
        """Load file (PDF or image) and preprocess it"""
        try:
            if file_path.suffix.lower() == '.pdf':
                image = ImagePreprocessor.convert_pdf_to_image(file_path)
            else:
                image = Image.open(file_path)

            if image is None:
                return None

            return ImagePreprocessor.normalize_image(image)

        except Exception as e:
            logger.error(f"Failed to load {file_path}: {e}")
            return None


class HashCalculator:
    """Calculate various perceptual hashes"""

    @staticmethod
    def calculate_hashes(image: Image.Image, hash_types: List[str]) -> Dict[str, str]:
        """Calculate specified hash types for an image"""
        hashes = {}

        if 'phash' in hash_types or 'all' in hash_types:
            hashes['phash'] = str(imagehash.phash(image))

        if 'dhash' in hash_types or 'all' in hash_types:
            hashes['dhash'] = str(imagehash.dhash(image))

        if 'ahash' in hash_types or 'all' in hash_types:
            hashes['ahash'] = str(imagehash.average_hash(image))

        return hashes

    @staticmethod
    def hamming_distance(hash1: str, hash2: str) -> int:
        """Calculate Hamming distance between two hash strings"""
        if len(hash1) != len(hash2):
            raise ValueError("Hash strings must be of equal length")

        return sum(c1 != c2 for c1, c2 in zip(hash1, hash2))


class SimilarityDetector:
    """Detect similar documents using hash comparison"""

    def __init__(self, threshold: int = 10):
        self.threshold = threshold

    def find_clusters(self, doc_hashes: List[DocumentHash], hash_type: str) -> List[Cluster]:
        """Find clusters of similar documents using the specified hash type

        Uses a clique-based approach: every document in a cluster must be
        similar (distance <= threshold) to ALL other documents in the cluster.
        This prevents false positives from transitive clustering.
        """
        # Get valid documents with hashes
        valid_docs = [doc for doc in doc_hashes if getattr(doc, hash_type) is not None]

        if not valid_docs:
            return []

        # Build distance matrix for all documents
        n = len(valid_docs)
        distance_matrix = [[0] * n for _ in range(n)]

        for i in range(n):
            for j in range(i + 1, n):
                hash_i = getattr(valid_docs[i], hash_type)
                hash_j = getattr(valid_docs[j], hash_type)
                distance = HashCalculator.hamming_distance(hash_i, hash_j)
                distance_matrix[i][j] = distance
                distance_matrix[j][i] = distance

        # Find cliques using a greedy approach
        visited = set()
        clusters = []
        cluster_id = 0

        for i in range(n):
            if i in visited:
                continue

            # Find all documents similar to document i
            candidates = {i}
            for j in range(n):
                if j != i and distance_matrix[i][j] <= self.threshold:
                    candidates.add(j)

            # Build maximal clique: keep only candidates that are similar to ALL members
            clique = {i}
            for candidate in candidates:
                if candidate == i:
                    continue

                # Check if candidate is similar to ALL current clique members
                is_similar_to_all = all(
                    distance_matrix[candidate][member] <= self.threshold
                    for member in clique
                )

                if is_similar_to_all:
                    clique.add(candidate)

            # Only create cluster if we have more than one member
            if len(clique) > 1:
                # Check if this clique is already covered by a previous cluster
                if not clique.issubset(visited):
                    cluster_members = sorted(list(clique))
                    cluster = self._build_cluster(
                        cluster_id,
                        cluster_members,
                        valid_docs,
                        hash_type
                    )
                    clusters.append(cluster)
                    cluster_id += 1
                    visited.update(clique)

        return clusters

    def _build_cluster(
        self,
        cluster_id: int,
        member_indices: List[int],
        valid_docs: List[DocumentHash],
        hash_type: str
    ) -> Cluster:
        """Build a cluster object with distance matrix"""
        documents = [valid_docs[i].filename for i in member_indices]

        # Build distance matrix
        n = len(member_indices)
        distance_matrix = [[0] * n for _ in range(n)]

        for i in range(n):
            for j in range(i + 1, n):
                hash_i = getattr(valid_docs[member_indices[i]], hash_type)
                hash_j = getattr(valid_docs[member_indices[j]], hash_type)
                distance = HashCalculator.hamming_distance(hash_i, hash_j)
                distance_matrix[i][j] = distance
                distance_matrix[j][i] = distance

        # Calculate average similarity score (1 - normalized distance)
        total_distance = sum(sum(row) for row in distance_matrix)
        max_distance = 64  # Typical hash size
        avg_distance = total_distance / (n * n - n) if n > 1 else 0
        similarity_score = 1 - (avg_distance / max_distance)

        return Cluster(
            cluster_id=cluster_id,
            size=len(documents),
            similarity_score=round(similarity_score, 3),
            documents=documents,
            hash_distances=distance_matrix
        )


class FraudDetector:
    """Main fraud detection orchestrator"""

    def __init__(
        self,
        input_dir: Path,
        hash_type: str = 'all',
        threshold: int = 10,
        verbose: bool = False
    ):
        self.input_dir = input_dir
        self.hash_type = hash_type
        self.threshold = threshold
        self.verbose = verbose

        if verbose:
            logger.setLevel(logging.DEBUG)

        self.preprocessor = ImagePreprocessor()
        self.hash_calculator = HashCalculator()
        self.similarity_detector = SimilarityDetector(threshold)

    def process_documents(self) -> List[DocumentHash]:
        """Process all documents in input directory"""
        supported_extensions = {'.pdf', '.png', '.jpg', '.jpeg'}
        files = [
            f for f in self.input_dir.iterdir()
            if f.is_file() and f.suffix.lower() in supported_extensions
        ]

        logger.info(f"Found {len(files)} documents to process")

        doc_hashes = []

        for file_path in files:
            logger.debug(f"Processing {file_path.name}")

            # Load and preprocess
            image = self.preprocessor.load_and_preprocess(file_path)

            if image is None:
                doc_hashes.append(DocumentHash(
                    filename=file_path.name,
                    error="Failed to load or preprocess"
                ))
                continue

            # Calculate hashes
            hash_types = [self.hash_type] if self.hash_type != 'all' else ['phash', 'dhash', 'ahash']
            hashes = self.hash_calculator.calculate_hashes(image, hash_types)

            doc_hash = DocumentHash(
                filename=file_path.name,
                phash=hashes.get('phash'),
                dhash=hashes.get('dhash'),
                ahash=hashes.get('ahash')
            )
            doc_hashes.append(doc_hash)

        return doc_hashes

    def detect_fraud(self) -> Report:
        """Run full fraud detection pipeline"""
        start_time = time.time()

        # Process all documents
        logger.info("Starting document processing...")
        doc_hashes = self.process_documents()

        # Detect clusters for each hash type
        all_clusters = []
        hash_types_to_check = []

        if self.hash_type == 'all':
            hash_types_to_check = ['phash', 'dhash', 'ahash']
        else:
            hash_types_to_check = [self.hash_type]

        for ht in hash_types_to_check:
            logger.info(f"Detecting clusters using {ht}...")
            clusters = self.similarity_detector.find_clusters(doc_hashes, ht)
            all_clusters.extend(clusters)

        # Build report
        processing_time = time.time() - start_time

        # Count documents in clusters
        clustered_docs = set()
        for cluster in all_clusters:
            clustered_docs.update(cluster.documents)

        total_docs = len([d for d in doc_hashes if d.error is None])
        isolated_docs = total_docs - len(clustered_docs)

        report = Report(
            summary={
                "total_documents": len(doc_hashes),
                "valid_documents": total_docs,
                "suspicious_clusters": len(all_clusters),
                "isolated_documents": isolated_docs,
                "processing_time_seconds": round(processing_time, 2)
            },
            clusters=[asdict(c) for c in all_clusters],
            processing_time=processing_time,
            hash_type_used=self.hash_type
        )

        logger.info(f"Detection complete in {processing_time:.2f}s")
        logger.info(f"Found {len(all_clusters)} suspicious clusters")

        return report

    def save_report(self, report: Report, output_path: Path):
        """Save report to JSON file"""
        with open(output_path, 'w') as f:
            json.dump(asdict(report), f, indent=2)
        logger.info(f"Report saved to {output_path}")


class HTMLVisualizer:
    """Generate HTML visualization of results"""

    @staticmethod
    def image_to_base64(image_path: Path) -> Optional[str]:
        """Convert image to base64 for embedding in HTML"""
        try:
            import base64
            from io import BytesIO

            # Open and resize image for thumbnail
            img = Image.open(image_path)
            img.thumbnail((300, 400), Image.Resampling.LANCZOS)

            # Convert to base64
            buffered = BytesIO()
            img.save(buffered, format="PNG")
            img_str = base64.b64encode(buffered.getvalue()).decode()
            return f"data:image/png;base64,{img_str}"
        except Exception as e:
            logger.warning(f"Failed to convert {image_path} to base64: {e}")
            return None

    @staticmethod
    def generate_html(report: Report, output_path: Path, input_dir: Path):
        """Generate HTML visualization"""
        html_content = f"""<!DOCTYPE html>
<html>
<head>
    <meta charset="UTF-8">
    <title>Invoice Fraud Detection Report</title>
    <style>
        body {{
            font-family: Arial, sans-serif;
            max-width: 1200px;
            margin: 0 auto;
            padding: 20px;
            background-color: #f5f5f5;
        }}
        h1 {{
            color: #333;
            border-bottom: 3px solid #007bff;
            padding-bottom: 10px;
        }}
        .summary {{
            background-color: white;
            padding: 20px;
            border-radius: 8px;
            margin-bottom: 20px;
            box-shadow: 0 2px 4px rgba(0,0,0,0.1);
        }}
        .summary-item {{
            display: inline-block;
            margin-right: 30px;
            margin-bottom: 10px;
        }}
        .summary-label {{
            font-weight: bold;
            color: #666;
        }}
        .summary-value {{
            color: #007bff;
            font-size: 1.2em;
        }}
        .cluster {{
            background-color: white;
            padding: 20px;
            border-radius: 8px;
            margin-bottom: 20px;
            box-shadow: 0 2px 4px rgba(0,0,0,0.1);
        }}
        .cluster-header {{
            background-color: #ff6b6b;
            color: white;
            padding: 10px;
            border-radius: 4px;
            margin-bottom: 15px;
        }}
        .cluster-info {{
            margin-bottom: 15px;
        }}
        .documents {{
            display: flex;
            flex-wrap: wrap;
            gap: 15px;
            margin: 20px 0;
        }}
        .document {{
            background-color: #f8f9fa;
            padding: 10px;
            border-radius: 8px;
            border: 2px solid #dee2e6;
            text-align: center;
            max-width: 320px;
            transition: transform 0.2s, box-shadow 0.2s;
        }}
        .document:hover {{
            transform: scale(1.02);
            box-shadow: 0 4px 12px rgba(0,0,0,0.15);
            border-color: #007bff;
        }}
        .document-thumbnail {{
            width: 100%;
            max-width: 300px;
            height: auto;
            border: 1px solid #ccc;
            border-radius: 4px;
            margin-bottom: 10px;
            cursor: pointer;
        }}
        .document-thumbnail:hover {{
            opacity: 0.8;
        }}
        .document-name {{
            font-size: 0.9em;
            color: #2c3e50;
            word-wrap: break-word;
            font-weight: 500;
        }}
        .lightbox {{
            display: none;
            position: fixed;
            z-index: 1000;
            left: 0;
            top: 0;
            width: 100%;
            height: 100%;
            background-color: rgba(0,0,0,0.9);
            justify-content: center;
            align-items: center;
        }}
        .lightbox img {{
            max-width: 90%;
            max-height: 90%;
            border: 3px solid white;
        }}
        .lightbox-close {{
            position: absolute;
            top: 20px;
            right: 40px;
            color: white;
            font-size: 40px;
            font-weight: bold;
            cursor: pointer;
        }}
        .distance-matrix {{
            margin-top: 15px;
            overflow-x: auto;
        }}
        table {{
            border-collapse: collapse;
            font-size: 0.9em;
        }}
        th, td {{
            border: 1px solid #ddd;
            padding: 8px;
            text-align: center;
        }}
        th {{
            background-color: #007bff;
            color: white;
        }}
        .low-distance {{
            background-color: #ffcccc;
        }}
        .metric {{
            display: inline-block;
            margin-right: 15px;
        }}
    </style>
</head>
<body>
    <h1>🔍 Invoice Fraud Detection Report</h1>

    <div class="summary">
        <h2>Summary</h2>
        <div class="summary-item">
            <span class="summary-label">Total Documents:</span>
            <span class="summary-value">{report.summary['total_documents']}</span>
        </div>
        <div class="summary-item">
            <span class="summary-label">Suspicious Clusters:</span>
            <span class="summary-value">{report.summary['suspicious_clusters']}</span>
        </div>
        <div class="summary-item">
            <span class="summary-label">Isolated Documents:</span>
            <span class="summary-value">{report.summary['isolated_documents']}</span>
        </div>
        <div class="summary-item">
            <span class="summary-label">Processing Time:</span>
            <span class="summary-value">{report.summary['processing_time_seconds']}s</span>
        </div>
        <div class="summary-item">
            <span class="summary-label">Hash Type:</span>
            <span class="summary-value">{report.hash_type_used}</span>
        </div>
    </div>
"""

        if report.clusters:
            html_content += "    <h2>⚠️ Suspicious Clusters</h2>\n"

            for cluster in report.clusters:
                html_content += f"""
    <div class="cluster">
        <div class="cluster-header">
            <strong>Cluster #{cluster['cluster_id'] + 1}</strong> -
            {cluster['size']} documents with {cluster['similarity_score']:.1%} similarity
        </div>

        <div class="cluster-info">
            <h3>Documents:</h3>
            <div class="documents">
"""
                for i, doc in enumerate(cluster['documents']):
                    # Get image path and convert to base64
                    img_path = input_dir / doc
                    img_base64 = HTMLVisualizer.image_to_base64(img_path)

                    if img_base64:
                        html_content += f"""                <div class="document">
                    <img src="{img_base64}"
                         alt="{doc}"
                         class="document-thumbnail"
                         onclick="openLightbox('{img_base64}', '{doc}')"
                         title="Click to enlarge">
                    <div class="document-name">📄 {doc}</div>
                </div>
"""
                    else:
                        html_content += f'                <div class="document"><div class="document-name">📄 {doc} (preview unavailable)</div></div>\n'

                html_content += """            </div>
        </div>

        <div class="distance-matrix">
            <h3>Hash Distance Matrix:</h3>
            <table>
                <tr>
                    <th></th>
"""
                for i, doc in enumerate(cluster['documents']):
                    html_content += f"                    <th>Doc {i+1}</th>\n"
                html_content += "                </tr>\n"

                for i, row in enumerate(cluster['hash_distances']):
                    html_content += f"                <tr>\n                    <th>Doc {i+1}</th>\n"
                    for j, distance in enumerate(row):
                        css_class = ' class="low-distance"' if 0 < distance <= 10 else ''
                        html_content += f"                    <td{css_class}>{distance}</td>\n"
                    html_content += "                </tr>\n"

                html_content += """            </table>
        </div>
    </div>
"""
        else:
            html_content += """
    <div class="cluster">
        <p style="color: #28a745; font-size: 1.2em;">✅ No suspicious clusters detected! All documents appear unique.</p>
    </div>
"""

        html_content += """
    <!-- Lightbox for enlarged images -->
    <div id="lightbox" class="lightbox" onclick="closeLightbox()">
        <span class="lightbox-close">&times;</span>
        <img id="lightbox-img" src="" alt="">
    </div>

    <script>
        function openLightbox(imgSrc, imgAlt) {
            document.getElementById('lightbox').style.display = 'flex';
            document.getElementById('lightbox-img').src = imgSrc;
            document.getElementById('lightbox-img').alt = imgAlt;
        }

        function closeLightbox() {
            document.getElementById('lightbox').style.display = 'none';
        }

        // Close lightbox with Escape key
        document.addEventListener('keydown', function(event) {
            if (event.key === 'Escape') {
                closeLightbox();
            }
        });
    </script>
</body>
</html>
"""

        with open(output_path, 'w') as f:
            f.write(html_content)

        logger.info(f"HTML visualization saved to {output_path}")


def main():
    """Main CLI entry point"""
    parser = argparse.ArgumentParser(
        description='Detect potentially fraudulent invoices using perceptual hashing',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  %(prog)s ./invoices --output report.json
  %(prog)s ./invoices --hash-type phash --threshold 8 --visualize report.html
  %(prog)s ./invoices --hash-type all --output report.json --visualize viz.html --verbose
        """
    )

    parser.add_argument(
        'input_dir',
        type=Path,
        help='Directory containing invoice files (PDF, PNG, JPG)'
    )

    parser.add_argument(
        '--hash-type',
        choices=['phash', 'dhash', 'ahash', 'all'],
        default='all',
        help='Type of perceptual hash to use (default: all)'
    )

    parser.add_argument(
        '--threshold',
        type=int,
        default=10,
        help='Maximum Hamming distance for similarity (default: 10)'
    )

    parser.add_argument(
        '--output',
        type=Path,
        default=Path('report.json'),
        help='Output JSON report file (default: report.json)'
    )

    parser.add_argument(
        '--visualize',
        type=Path,
        help='Generate HTML visualization at specified path'
    )

    parser.add_argument(
        '--verbose',
        action='store_true',
        help='Enable verbose logging'
    )

    args = parser.parse_args()

    # Validate input directory
    if not args.input_dir.exists():
        logger.error(f"Input directory does not exist: {args.input_dir}")
        sys.exit(1)

    if not args.input_dir.is_dir():
        logger.error(f"Input path is not a directory: {args.input_dir}")
        sys.exit(1)

    # Run fraud detection
    detector = FraudDetector(
        input_dir=args.input_dir,
        hash_type=args.hash_type,
        threshold=args.threshold,
        verbose=args.verbose
    )

    report = detector.detect_fraud()

    # Save JSON report
    detector.save_report(report, args.output)

    # Generate HTML visualization if requested
    if args.visualize:
        HTMLVisualizer.generate_html(report, args.visualize, args.input_dir)

    # Print summary
    print("\n" + "="*60)
    print("FRAUD DETECTION SUMMARY")
    print("="*60)
    print(f"Total documents processed: {report.summary['total_documents']}")
    print(f"Suspicious clusters found: {report.summary['suspicious_clusters']}")
    print(f"Isolated documents: {report.summary['isolated_documents']}")
    print(f"Processing time: {report.summary['processing_time_seconds']}s")
    print("="*60)

    if report.summary['suspicious_clusters'] > 0:
        print("\n⚠️  WARNING: Suspicious clusters detected!")
        print(f"Check the report at: {args.output}")
        if args.visualize:
            print(f"View visualization at: {args.visualize}")
    else:
        print("\n✅ No suspicious documents found!")


if __name__ == '__main__':
    main()
