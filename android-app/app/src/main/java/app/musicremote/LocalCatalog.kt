package app.musicremote

import java.text.Normalizer

/** Browse and search what is on the phone, for when the server is out of reach. Accents and case are ignored, like the server's search. */
object LocalCatalog {
    private val diacritics = Regex("\\p{Mn}+")
    private val nonWord = Regex("[^\\p{L}\\p{N}]+")
    private val bracketed = Regex("\\([^)]*\\)|\\[[^\\]]*\\]")

    fun norm(s: String): String = Normalizer.normalize(s.lowercase(), Normalizer.Form.NFD).replace(diacritics, "")

    /**
     * What groups the spellings of one artist, like the server's `artist_key`: case, accents, punctuation, bracketed
     * parts and a leading "The" are ignored ("Matthieu Boré" = "Matthieu Bore", "AC/DC" = "Ac-Dc", "The Beatles" = "Beatles").
     */
    fun artistKey(s: String): String {
        val key = norm(s.trim()).replace("&", " and ").removePrefix("the ").replace(bracketed, "").replace(nonWord, "")
        return key.ifEmpty { s.trim().lowercase() } // an artist called "!!!"
    }

    private fun present() = LocalLibrary.albums.value.filter { it.tracksOnPhone > 0 }

    fun albums(artist: String? = null): List<Album> {
        val key = artist?.let(::artistKey)
        return present().map { it.detail.album }.filter { key == null || it.artist?.let(::artistKey) == key }
    }

    fun artists(): List<ArtistItem> =
        albums().filter { !it.variousArtists && !it.artist.isNullOrBlank() }
            .groupBy { artistKey(it.artist!!) }.map { (_, list) -> ArtistItem(shownSpelling(list.map { it.artist!! }), list.size) }
            .sortedBy { norm(it.name) }

    /** The most used spelling; on a tie the accented one ("Boré" over "Bore"), then the first in alphabetical order, as the server's `/artists`. */
    private fun shownSpelling(spellings: List<String>): String =
        spellings.groupingBy { it }.eachCount().entries
            .sortedWith(
                compareByDescending<Map.Entry<String, Int>> { it.value }
                    .thenByDescending { e -> e.key.count { it.code > 127 } }
                    .thenBy { it.key.lowercase() },
            )
            .first().key

    fun search(query: String): SearchResult {
        val tokens = norm(query).split(nonWord).filter { it.isNotEmpty() }
        if (tokens.isEmpty()) return SearchResult(query)
        fun matches(vararg fields: String?): Boolean {
            val hay = norm(fields.filterNotNull().joinToString(" "))
            return tokens.all { hay.contains(it) }
        }
        val albums = present().map { it.detail }
        return SearchResult(
            query = query,
            albums = albums.map { it.album }.filter { matches(it.name, it.artist) }.take(12),
            artists = artists().filter { matches(it.name) }.take(12),
            tracks = albums.flatMap { d -> d.tracks.filter { matches(it.title, it.artist ?: d.album.artist, d.album.name) }.map { it.copy(albumName = d.album.name) } }
                .filter { LocalLibrary.trackFile(it.id) != null }.take(30),
        )
    }
}
