# How Nagar Seva routes a complaint and sets its priority

## 1. Routing (the main job)

1. **Text model.** The complaint text goes to a fine-tuned **MuRIL** classifier (English, Hindi, Marathi) that returns a
   probability for each of the 8 categories. Probabilities are temperature-scaled on a validation set so that "90 %" means
   about 90 %. If MuRIL or `torch` is not installed, the older TF-IDF + Logistic Regression model is used instead
   (`TEXT_MODEL=auto|muril|tfidf`).
2. **Gate.** The complaint is routed automatically only if the top probability is at least the threshold, the gap to the
   second category is at least the margin, and the category is not `Other`. Otherwise it goes to the admin review queue.
   Threshold and margin come from `ml/models/muril/muril_meta.json`; `ROUTE_THRESHOLD` / `ROUTE_MARGIN` in `.env` override them.
3. **Emergency phrases** (open manhole, live wire ...) always go to a person. They get the separate **Urgent** flag; this is
   not a priority level.
4. **Photo (optional) and description (optional).** The citizen needs one of them. A MobileNetV3-Large model labels the
   photo Drainage / Garbage / Roads / Streetlight / Unclear (`services/fusion.py`, `decide()`):

   | Situation | Result |
   |---|---|
   | Photo only, model at least 60 % sure of a problem | category from the photo, routed automatically |
   | Photo only, "Unclear" or under 60 % | admin review queue |
   | Text says "Other" (vague), photo clear | category from the photo, routed automatically |
   | Text unsure between two categories, photo names one of them | the photo breaks the tie, routed automatically |
   | Text below the gate but at least 40 %, photo agrees | routed automatically |
   | Text confident, photo shows a different known problem | **admin review queue**, both shown to the reviewer |
   | Photo unclear or under 60 % | ignored, the text decides as before |

   The 60 % limit is `IMAGE_MIN_CONF` in `.env`. Citizens see only the outcome ("Sent to ..." or "our team will check it");
   confidence, reasons and the photo analysis are for staff.

## 2. Priority (secondary, location only)

A complaint is **High priority** if, and only if, its pin is within `PUBLIC_PLACE_RADIUS_M` metres (default 200) of a
school or college, hospital or clinic, bus station, railway station or marketplace, according to OpenStreetMap.
Everything else is **Normal** and has no label. The wording of the complaint, the category and the number of reports
do not change it. The stored reason names the place and the distance, so it can be checked on a map.

* Citizens never see priority; staff do.
* If the map service is down or there is no pin, the record says so (`basis: unknown`). Only then are the "near a school /
  hospital" fields of the API used as a fallback (`basis: form`).
* Old rows with the legacy levels (critical / medium / low) still display; `services/severity.py` is kept only for the
  emergency phrase list and for the earlier priority study.

## 3. Known limits

* Distance is measured to the centre point OpenStreetMap stores for a place, so a very large campus can look farther
  away than its fence really is. OpenStreetMap coverage differs between towns.
* The photo model was trained on public datasets (`ml/data_images/final/manifest.csv` lists the source of every image)
  and tested on the same sources (93.1 % on its full test set). It has not been tested on photos taken by citizens, and
  photos that look very different from the training data (night, blur, unusual angles) will often come out "Unclear"
  and go to a person. Collecting real phone photos is the main way to improve it.
* Water Supply, Public Health and Encroachment have no photo class yet.
