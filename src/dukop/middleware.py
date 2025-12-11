def reverse_proxy(get_response):
    def process_request(request):
        if "x-forwarded-for" in request.headers:
            request.META["REMOTE_ADDR"] = request.headers["x-forwarded-for"]
        return get_response(request)

    return process_request
