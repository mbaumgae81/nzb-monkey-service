import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class UiSemanticsTests(unittest.TestCase):
    def test_global_styles_cover_focus_disabled_and_phone_layout(self):
        source = (ROOT / 'app.py').read_text()
        self.assertIn('button:focus-visible', source)
        self.assertIn('button:disabled', source)
        self.assertIn('@media(max-width:600px)', source)
        self.assertIn('--primary', source)
        self.assertIn('--danger', source)

    def test_dashboard_actions_have_semantic_classes_and_mobile_scroll(self):
        source = (ROOT / 'dashboard_ui.py').read_text()
        self.assertIn("b.className=action==='delete'?'action-danger':'action-secondary'", source)
        self.assertIn('.queue-actions{display:grid;gap:.5rem;width:100%}', source)
        self.assertIn('#qtable-wrap{overflow-x:auto', source)
        self.assertIn('#qtable{width:100%;table-layout:fixed', source)
        self.assertIn('#qtable col:nth-child(3),#qtable col:nth-child(4){width:12rem}', source)
        self.assertIn('#qtable col:nth-child(6){width:14rem}', source)
        self.assertIn('@media(max-width:600px){nav{position:static}#qtable{min-width:72rem}', source)
        self.assertIn('Für alle Spalten und Aktionen horizontal wischen.', source)
        self.assertIn('td:nth-child(3),td:nth-child(4),td:nth-child(5){white-space:nowrap', source)
        self.assertIn('aria-label="Warteschlange horizontal scrollbar"', source)
        self.assertIn('setActiveTab(which)', source)
        self.assertIn('class=current-job', source)

    def test_queue_settings_are_secondary_to_enqueue(self):
        source = (ROOT / 'queue_ui.py').read_text()
        self.assertIn('id=savesab class=action-secondary', source)
        self.assertIn('id=enqueue', source)
