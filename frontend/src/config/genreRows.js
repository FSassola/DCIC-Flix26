/**
 * Configuración de filas por género para la vista Home.
 * Los valores `genre` coinciden exactamente con el dataset en inglés,
 * y cada género posee un pool de títulos creativos en los 5 idiomas soportados.
 */

export const GENRE_ROWS_CONFIG = [
  {
    alias: 'drama',
    genre: 'Drama',
    titles: {
      es: [
        'Preparen los pañuelos',
        'Historias que dejan marca',
        'Emociones a flor de piel',
        'Drama del bueno',
      ],
      en: [
        'Grab the tissues',
        'Stories that stay with you',
        'Emotional rollercoasters',
        'Critically acclaimed drama',
      ],
      pt: [
        'Prepare os lenços',
        'Histórias que deixam marca',
        'Emoções à flor da pele',
        'Drama de tirar o fôlego',
      ],
      fr: [
        'Sortez les mouchoirs',
        'Des histoires inoubliables',
        'Émotions à fleur de peau',
        'Drames incontournables',
      ],
      de: [
        'Taschentücher bereithalten',
        'Geschichten, die bleiben',
        'Große Gefühle',
        'Packende Dramen',
      ],
    },
  },
  {
    alias: 'horror',
    genre: 'Horror',
    titles: {
      es: [
        'No apto para cobardes',
        'Mejor con la luz prendida',
        'Pesadillas garantizadas',
        'Escalofriantes y sin piedad',
      ],
      en: [
        'Not for the faint of heart',
        'Keep the lights on',
        'Guaranteed nightmares',
        'Chills down your spine',
      ],
      pt: [
        'Não recomendado para medrosos',
        'Melhor assistir de luz acesa',
        'Pesadelos garantidos',
        'Arrepios do começo ao fim',
      ],
      fr: [
        'Âmes sensibles s’abstenir',
        'Gardez la lumière allumée',
        'Cauchemars garantis',
        'Frissons assurés',
      ],
      de: [
        'Nichts für schwache Nerven',
        'Lass lieber das Licht an',
        'Albträume garantiert',
        'Gänsehaut pur',
      ],
    },
  },
  {
    alias: 'fantasy',
    genre: 'Fantasy',
    titles: {
      es: [
        'Tu próxima aventura',
        'Entre caballeros y princesas',
        'Mundos donde todo es posible',
        'Magia, reinos y leyendas',
      ],
      en: [
        'Your next adventure',
        'Knights, magic & realms',
        'Worlds beyond imagination',
        'Epic tales & legends',
      ],
      pt: [
        'Sua próxima aventura',
        'Entre cavaleiros e magia',
        'Mundos onde tudo é possível',
        'Reinos, feitiços e lendas',
      ],
      fr: [
        'Votre prochaine aventure',
        'Chevaliers, magie et royaumes',
        'Des mondes sans limites',
        'Contes épiques et légendes',
      ],
      de: [
        'Dein nächstes Abenteuer',
        'Ritter, Magie & Königreiche',
        'Welten voller Wunder',
        'Sagenhafte Legenden',
      ],
    },
  },
  {
    alias: 'scifi',
    genre: 'Sci-Fi',
    titles: {
      es: [
        'Al infinito y más allá',
        'Viajes en el tiempo y galaxias',
        'El futuro ya llegó',
        'Odiseas de ciencia ficción',
      ],
      en: [
        'To infinity and beyond',
        'Time travel & distant galaxies',
        'Sci-Fi futures',
        'Beyond the stars',
      ],
      pt: [
        'Ao infinito e além',
        'Viagens no tempo e galáxias',
        'O futuro já chegou',
        'Odisseias de ficção científica',
      ],
      fr: [
        'Vers l’infini et au-delà',
        'Voyages temporels et galaxies',
        'Le futur est déjà là',
        'Odyssées de science-fiction',
      ],
      de: [
        'Bis zur Unendlichkeit und weiter',
        'Zeitreisen & ferne Galaxien',
        'Die Zukunft hat begonnen',
        'Sci-Fi-Odysseen',
      ],
    },
  },
  {
    alias: 'comedy',
    genre: 'Comedy',
    titles: {
      es: [
        'Para desconectar un rato',
        'Risas aseguradas',
        'Cero drama, pura comedia',
        'Buen humor para hoy',
      ],
      en: [
        'Time to unwind',
        'Guaranteed laughs',
        'Zero drama, pure comedy',
        'Feel-good comedies',
      ],
      pt: [
        'Para relaxar e dar risada',
        'Gargalhadas garantidas',
        'Zero drama, pura comédia',
        'Comédias para levantar o astral',
      ],
      fr: [
        'Pour déconnecter un moment',
        'Rires garantis',
        'Zéro drame, pure comédie',
        'Comédies bonne humeur',
      ],
      de: [
        'Zeit zum Abschalten',
        'Lacher garantiert',
        'Null Drama, pure Komödie',
        'Gute-Laune-Filme',
      ],
    },
  },
  {
    alias: 'action',
    genre: 'Action',
    titles: {
      es: [
        'Adrenalina pura',
        'Explosiones y persecuciones',
        'Sin respiro',
        'Acción de alto voltaje',
      ],
      en: [
        'Pure adrenaline',
        'Non-stop action',
        'Edge of your seat',
        'High-octane thrills',
      ],
      pt: [
        'Adrenalina pura',
        'Explosões e perseguições',
        'Sem fôlego',
        'Ação de alta voltagem',
      ],
      fr: [
        'Adrénaline pure',
        'Explosions et courses-poursuites',
        'Sans temps mort',
        'Action à couper le souffle',
      ],
      de: [
        'Pures Adrenalin',
        'Explosionen & Verfolgungsjagden',
        'Ohne Atempause',
        'Action auf Hochtouren',
      ],
    },
  },
];

const SESSION_STORAGE_KEY = 'dcic_flix_genre_title_indices';

/**
 * Devuelve un mapa `{ [alias]: index }` estable durante toda la sesión del navegador.
 * Al cambiar de idioma se conserva el índice elegido para evitar parpadeos;
 * al iniciar una nueva sesión aparecen combinaciones frescas.
 */
export function getSessionGenreTitleIndices() {
  try {
    const raw = sessionStorage.getItem(SESSION_STORAGE_KEY);
    if (raw) {
      const parsed = JSON.parse(raw);
      const isValid = GENRE_ROWS_CONFIG.every(
        (row) => typeof parsed[row.alias] === 'number',
      );
      if (isValid) return parsed;
    }
  } catch {
    // Si sessionStorage no está disponible, se genera en memoria.
  }

  const indices = {};
  for (const row of GENRE_ROWS_CONFIG) {
    const poolSize = row.titles.es.length;
    indices[row.alias] = Math.floor(Math.random() * poolSize);
  }

  try {
    sessionStorage.setItem(SESSION_STORAGE_KEY, JSON.stringify(indices));
  } catch {
    // Ignorar errores de cuota o modo privado.
  }

  return indices;
}

export function getGenreRowTitle(rowConfig, language, indices) {
  const pool = rowConfig.titles[language] || rowConfig.titles.es;
  const idx = indices?.[rowConfig.alias] ?? 0;
  return pool[idx % pool.length];
}
