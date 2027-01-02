# Hierarchy 024 ready for bundle

Corrected core/segment_engine/standard_hierarchy.py and its matching focused test file. Arm, leg, eye and side hair classification now recognizes explicit L/R and left/right tokens, including camel case and numbered variants. Lower, light, lace and bright no longer falsely select a side. Forearm is also protected from the embedded ear substring. No other product changes in this follow-up.

Regression exit 0, 41/41 passed in 7.26s including focused hierarchy and folded arm cases. See acceptance/folded-024/pytest-d.log. Independent in-memory rebuilding of the exact Lucy-final 38, Nova-materials 46 and verified Kenney 37 layer manifests changed only arm_lower_R in each source from 身体/手臂/左臂 to 身体/手臂/右臂 with parent Part_ArmR. All 121 names, order, files and part_id values are unchanged. See acceptance/folded-024/hierarchy-readback.json.

Original input artifacts have been preserved. Previously exported Lucy-final and isolated materials keep their earlier display path until rebuilt. Newly generated hierarchies will carry the fix. The ownership split and this correction are ready for root's next bundle.
