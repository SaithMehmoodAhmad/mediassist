
async function streamPatientSummary(patientId, token) {
    const summaryContainer = document.getElementById("summary");

    summaryContainer.textContent = "Loading patient summary...";

    try {
        const response = await fetch(
            `/ai/patients/${patientId}/stream-sse/`,
            {
                headers: {
                    "Authorization": `Bearer ${token}`,
                    "Accept": "text/event-stream"
                }
            }
        );

        if (!response.ok) {
            throw new Error(`Request failed: ${response.status}`);
        }

        if (!response.body) {
            throw new Error("Streaming response is not available.");
        }

        const reader = response.body.getReader();
        const decoder = new TextDecoder();

        let buffer = "";
        let summary = "";

        // Read the response as it arrives
        while (true) {
            const { done, value } = await reader.read();

            if (done) {
                break;
            }

            // Convert bytes into text
            buffer += decoder.decode(value, { stream: true });

            // SSE events end with a blank line
            const events = buffer.split(/\r?\n\r?\n/);

            // Keep the last incomplete event in the buffer
            buffer = events.pop() || "";

            for (const eventText of events) {
                let eventName = "message";
                let data = "";

                // Parse the SSE event
                for (const line of eventText.split(/\r?\n/)) {
                    if (line.startsWith("event:")) {
                        eventName = line.slice(6).trim();
                    }

                    if (line.startsWith("data:")) {
                        data += line.slice(5).trim();
                    }
                }

                if (!data) {
                    continue;
                }

                const eventData = JSON.parse(data);

                // Handle patient metadata
                if (eventName === "metadata") {
                    summaryContainer.textContent =
                        `Summary for ${eventData.patient_name}\n\n`;
                }

                // Handle Gemini text chunks
                else if (eventName === "message") {
                    summary += eventData.token;

                    // textContent safely displays text
                    summaryContainer.textContent = summary;
                }

                // Handle completion
                else if (eventName === "done") {
                    console.log("Summary complete!");
                }

                // Handle errors
                else if (eventName === "error") {
                    summaryContainer.textContent +=
                        `\n\nError: ${eventData.message}`;
                }
            }
        }

    } catch (error) {
        summaryContainer.textContent =
            `Unable to generate summary: ${error.message}`;
    }
}
