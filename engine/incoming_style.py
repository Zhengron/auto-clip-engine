"""Select a reusable palette relationship using measured material evidence."""
import json
from pathlib import Path
from statistics import median


def select_style(assets):
    library = json.loads((Path(__file__).parent / 'templates/incoming_style_profiles.json').read_text(encoding='utf-8'))
    frames = [a.metrics['frame'] for a in assets if a.metrics.get('frame')]
    luminance = median([f['mean_luminance'] for f in frames]) if frames else None
    texture = median([f['laplacian_variance'] for f in frames]) if frames else None
    background = 'dark' if luminance is not None and luminance < 85 else 'textured' if texture is not None and texture > 500 else 'bright'
    profile = next(p for p in library['profiles'] if p['background'] == background)
    return {**profile, 'library_version': library['version'], 'source': library['source'],
            'evidence': {'median_luminance': luminance, 'median_edge_variance': texture,
                         'measurement_scope': 'sampled_frames_of_selected_sources',
                         'fallback': not bool(frames)}}
