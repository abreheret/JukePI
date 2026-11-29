package app.musicremote

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotEquals
import org.junit.Test

class LocalCatalogTest {
    private fun key(s: String) = LocalCatalog.artistKey(s)

    @Test
    fun spellingsOfOneArtistShareAKey() {
        assertEquals(key("Matthieu Boré"), key("Matthieu Bore"))
        assertEquals(key("Noir Désir"), key("NOIR DESIR"))
        assertEquals(key("Ásgeir Trausti"), key("Asgeir Trausti"))
        assertEquals(key("AC/DC"), key("Ac-Dc"))
        assertEquals(key("OrelSan"), key("Orelsan"))
        assertEquals(key("The Beatles"), key("Beatles"))
        assertEquals(key("Simon & Garfunkel"), key("Simon and Garfunkel"))
        assertEquals(key("New Power Generation (Prince)"), key("New Power Generation"))
        assertEquals("matthieubore", key("Matthieu Boré"))
    }

    @Test
    fun differentArtistsStayApart() {
        assertNotEquals(key("Queen"), key("Queen + Paul Rodgers"))
        assertNotEquals(key("Theory of a Deadman"), key("ory of a Deadman"))
        assertEquals("!!!", key("!!!"))
    }
}
