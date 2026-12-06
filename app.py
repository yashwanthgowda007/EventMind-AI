import streamlit as st

# Page configuration
st.set_page_config(
    page_title="EventMind AI",
    page_icon="🎓",
    layout="wide"
)

# Application title
st.title("🎓 EventMind AI")
st.subheader("Intelligent College Event Planning Assistant")

st.write(
    "Plan college events with AI-powered planning, "
    "budget analysis and policy verification."
)

st.divider()

# Event details
st.header("Create Your Event")

with st.form("event_form"):

    event_name = st.text_input("Event Name")

    event_type = st.selectbox(
        "Event Type",
        [
            "Technical Fest",
            "Cultural Fest",
            "Workshop",
            "Sports Event",
            "Seminar"
        ]
    )

    col1, col2 = st.columns(2)

    with col1:
        participants = st.number_input(
            "Expected Participants",
            min_value=1,
            value=100
        )

    with col2:
        budget = st.number_input(
            "Total Budget (₹)",
            min_value=1000,
            value=25000
        )

    venue = st.selectbox(
        "Preferred Venue",
        ["Auditorium", "Seminar Hall", "College Ground", "Classroom"]
    )

    description = st.text_area("Describe Your Event")

    submitted = st.form_submit_button("Create Event Proposal")

    if submitted:
        if event_name.strip():
            st.success("Event details submitted successfully!")

            st.subheader("Event Summary")

            st.write("**Event:**", event_name)
            st.write("**Type:**", event_type)
            st.write("**Participants:**", participants)
            st.write("**Budget:** ₹", budget)
            st.write("**Venue:**", venue)
            st.write("**Description:**", description)

            st.info(
                "Your event is ready for AI planning. "
                "Agent integration will be added in the next stages."
            )
        else:
            st.error("Please enter an event name.")