# Demonstrating the historical FD001 maintenance workflow

Start the application using the [Windows instructions](README.md). Open http://127.0.0.1:8000/ and sign in using the engineer configured on this installation. On an empty installation, import engine 100 with the replay command in the README.

## Presentation walkthrough

1. Sign in and select **NASA-FD001-HIST-100**. Overview shows fleet counts and the selected cycle. Refresh pulls changes made in another client.
2. Open **Monitoring**. Reset to the first cycle, select a sensor, choose a playback speed and press **Play**. Chart values and sensor tiles follow the selected historical cycle. Pause or use the slider, Previous and Next. At the final cycle, Play starts again from the beginning.
3. Open **Analytics** and choose a late cycle. Inspect the two scores, threshold lines, flags and ranked sensor deviations. The trend plot has separate series for risk and anomaly scores and their cutoffs.
4. Open **AI assistant** for that cycle. Click **Retrieve evidence**. Inspect the saved excerpts, IDs, cosine scores and source references. Select an existing snapshot when appropriate.
5. Click **Generate recommendation** if that snapshot has no saved report. Gemini generation is explicit. A saved report appears directly for an already processed snapshot. An evidence-only report displays its fallback reason and no generated action list. A valid empty retrieval explicitly displays insufficient evidence. To demonstrate a new live generation use a previously unprocessed snapshot and a configured local key.
6. Open the engineer review. Enter a comment and choose **Approve** or **Reject**. After approval, select inspection, preventive or corrective, describe the educational action and record it. Existing final decisions are shown with reviewer ID and time.
7. In **History**, follow the action’s recommendation link to its original assessment, cycle and evidence. The review queue shows the final decision. Reading and assessment tables also let you open cases without a maintenance action.


For a clear comparison, pause at cycle 1 and record the displayed scores, thresholds and largest signed deviation. Move to cycle 200 and compare the same quantities and units. An anomaly flag measures departure from the early-life proxy. The logistic score ranks evidence for failure within the inclusive 30-cycle horizon. Neither establishes a mechanical diagnosis.

**Offline presentation.** Start with the packaged encoder, index and model files and installed dependencies. Stop the server with Ctrl+C and use this command from the project folder to disable Gemini for this process, including when the local configuration contains a key.

~~~powershell
.\.venv\Scripts\python.exe -c "import os,uvicorn; os.environ['GEMINI_API_KEY']=''; uvicorn.run('app.main:app',host='127.0.0.1',port=8000)"
~~~

Use a snapshot with relevant evidence and no existing report. Generate a report, point out the evidence-only badge, missing-key reason, citations and empty suggested actions. Approve only if the educational findings merit review. Enter your own observation as the inspection action. Reopening an existing report displays its original generation mode. End by following the saved action back to its evidence and cycle. Restart with the normal README command to restore local Gemini settings.
