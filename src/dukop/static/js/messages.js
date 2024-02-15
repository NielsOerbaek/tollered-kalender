$(function () {
    $(".close").click(function() {
        $(this).closest(".card-messages").hide("fast");
    });
});
