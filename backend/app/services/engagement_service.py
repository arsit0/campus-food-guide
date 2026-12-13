from app.core.responses import paginated_response
from app.repositories.catalog_repository import CatalogRepository, SCORE
from app.repositories.engagement_repository import EngagementRepository
from app.services.catalog_service import dish, restaurant, require_item, numeric


class EngagementService:
    def __init__(self, session, user_id):
        self.session = session
        self.user_id = user_id
        self.writer = EngagementRepository(session)
        self.catalog = CatalogRepository(session, user_id)

    def rate(self, dish_id, score):
        try:
            self.writer.require_user(self.user_id)
            self.writer.require_target('dish', dish_id, active=True)
            self.writer.write_rating(self.user_id, dish_id, score)
            self.session.commit()
        except Exception:
            self.session.rollback()
            raise
        # Read after commit, with a new snapshot. The public object may since have gone offline.
        # The rating was valid at commit; read its statistics without a visibility predicate.
        rows = self.catalog.rows('''SELECT d.dish_id, mine.score my_score,
            a.score_average user_score_average, COALESCE(a.rating_count,0) user_rating_count,
            ''' + SCORE + ''' rating_score FROM dish d
            LEFT JOIN (SELECT dish_id, SUM(score) score_sum, AVG(score) score_average,
            COUNT(rating_id) rating_count FROM dish_rating GROUP BY dish_id) a ON a.dish_id=d.dish_id
            JOIN dish_rating mine ON mine.dish_id=d.dish_id AND mine.user_id=:user_id
            WHERE d.dish_id=:dish_id''', user_id=self.user_id,dish_id=dish_id)
        return {key:numeric(value) for key,value in require_item(rows).items()}

    def favorite(self, kind, target_id, enabled):
        try:
            self.writer.require_user(self.user_id)
            self.writer.require_target(kind, target_id, active=enabled)
            self.writer.write_favorite(kind, self.user_id, target_id, enabled)
            self.session.commit()
        except Exception:
            self.session.rollback()
            raise
        return {'is_favorited':enabled}

    def favorites(self, kind, page, page_size):
        if kind == 'note':
            from app.services.note_service import NoteService
            return NoteService(self.session,self.user_id).page('favorites',page,page_size)
        elif kind == 'dish':
            rows,total = self.catalog.dishes(channel='favorites',favorite_list=True,page=page,page_size=page_size)
            serialize = dish
        else:
            rows,total = self.catalog.restaurants(favorite_list=True,page=page,page_size=page_size)
            serialize = restaurant
        return paginated_response([serialize(row) for row in rows],page=page,page_size=page_size,total=total)
