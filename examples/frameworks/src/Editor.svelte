<script>
    let title = $state("");
    let saved = $state(false);

    function submit(event) {
        event.preventDefault();
        saved = true;
    }
</script>

<form aria-label="Draft editor" onsubmit={submit}>
    <label for="title-field">Draft title</label>
    <input id="title-field" bind:value={title} required />
    <button data-testid="save-draft" type="submit">Save draft</button>
    {#if saved}
        <p role="status">Draft saved</p>
    {/if}
</form>
